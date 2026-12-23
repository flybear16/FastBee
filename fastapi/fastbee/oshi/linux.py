"""The slice of OSHI 6.6.5 (oshi-core, the jar the backend ships) that Server.copyTo() reads on a
Linux host: the processor's time and count, the memory and the file stores.

Every reading opens the same /proc or /sys file its Java class opens and does the same arithmetic
on it, under the Java names, so the two can be read side by side: oshi.driver.linux.proc.CpuStat
and Auxv, oshi.hardware.platform.linux.LinuxCentralProcessor and LinuxGlobalMemory,
oshi.software.os.linux.LinuxOperatingSystem and LinuxFileSystem.  What the backend does not
serialize is not read: the UUID and label maps of LinuxFileSystem.getFileStores().
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass

from fastbee.web.errors import JavaError

# TickType, in order
USER, NICE, SYSTEM, IDLE, IOWAIT, IRQ, SOFTIRQ, STEAL = range(8)

PROC = "/proc"
_STAT = PROC + "/stat"
_MEMINFO = PROC + "/meminfo"
_MOUNTS = PROC + "/mounts"
_AUXV = PROC + "/self/auxv"
_CPUINFO = PROC + "/cpuinfo"
_AT_CLKTCK = 17

# oshi.properties: oshi.pseudo.filesystem.types, oshi.network.filesystem.types and, as the JDK's
# glob PathMatcher reads them, oshi.os.linux.filesystem.path.excludes
PSEUDO_FS_TYPES = frozenset(
    "anon_inodefs,autofs,bdev,binfmt_misc,bpf,cgroup,cgroup2,configfs,cpuset,dax,debugfs,devpts,devtmpfs,drm,"
    "ecryptfs,efivarfs,fuse,fusectl,hugetlbfs,inotifyfs,mqueue,nfsd,overlay,proc,procfs,pstore,rootfs,rpc_pipefs,"
    "securityfs,selinuxfs,sunrpc,sysfs,systemd-1,tracefs,usbfs,procfs,devfs,ctfs,fdescfs,objfs,mntfs,sharefs,lofs,"
    "squashfs".split(",")
)
NETWORK_FS_TYPES = frozenset("afs,cifs,smbfs,sshfs,ncpfs,ncp,nfs,nfs4,gfs,gds2,glusterfs".split(","))

_WHITESPACE = re.compile(r"\s+")  # ParseUtil.whitespaces
_LINE_END = re.compile(r"\r\n|\r|\n")
_CPU_DIRECTORY = re.compile(r"cpu\d+")

_LINUX_PATH_EXCLUDES = ("/run**", "/sys**", "/proc**", "/dev", "**/shm")
_LINUX_VOLUME_EXCLUDES: tuple[str, ...] = ()

# BytePrefixUtils.parseBytes: a number, optional space, an optional SI or IEC prefix
_MEMORY_SIZE = re.compile(r"\s*(\d+)\s*([kKmMgGtT]?)[iI]?[bB]?\s*")
# BytePrefixUtils.parseDecimalMemoryScaleToBinary
_MEMORY_SCALE = {"": 1, "b": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}


def _read_file(path: str) -> list[str]:
    """FileUtil.readFile: the lines of a text file; none when it cannot be read or decoded."""
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    lines = _LINE_END.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _split_whitespace(text: str, limit: int = 0) -> list[str]:
    """Pattern.split on \\s+: a limit of 0 drops the trailing empty strings."""
    parts = _WHITESPACE.split(text) if limit <= 0 else _WHITESPACE.split(text, maxsplit=limit - 1)
    while limit <= 0 and len(parts) > 1 and parts[-1] == "":
        parts.pop()
    return parts


def _parse_long(text: str, default: int = 0) -> int:
    """ParseUtil.parseLongOrDefault: Long.parseLong, which reads no sign but the first one and no whitespace."""
    if re.fullmatch(r"[+-]?\d+", text) is None:
        return default
    value = int(text, 10)
    return value if -(2**63) <= value < 2**63 else default  # outside a long: NumberFormatException


# ---------------------------------------------------------------- CpuStat.getSystemCpuLoadTicks


def _cpu_stat_ticks() -> list[int]:
    """The jiffies of /proc/stat's first line by TickType; guest time is part of user and nice."""
    ticks = [0] * 8
    stat = _read_file(_STAT)[:1]
    if not stat:
        return ticks
    fields = _split_whitespace(stat[0])
    if len(fields) <= IDLE:  # not even user/nice/system/idle
        return ticks
    return [_parse_long(fields[i + 1]) for i in range(8)]  # the first field is "cpu"


# ---------------------------------------------------------------- LinuxOperatingSystem.getHz


def _auxv() -> dict[int, int]:
    """Auxv.queryAuxv(): /proc/self/auxv as {type: value} over native longs."""
    try:
        with open(_AUXV, "rb") as handle:
            data = handle.read()
    except OSError:
        data = b""
    size = ctypes.sizeof(ctypes.c_long)  # JNA's Native.LONG_SIZE: 8 on the 64-bit JVM the backend runs
    native = ("<" if sys.byteorder == "little" else ">") + ("q" if size == 8 else "i")

    def read_long(position: int) -> int:  # FileUtil.readLongFromBuffer: 0 past the end
        return struct.unpack_from(native, data, position)[0] if position + size <= len(data) else 0

    auxv: dict[int, int] = {}
    position = 0
    while True:
        key = read_long(position) & 0xFFFFFFFF  # NativeLong.intValue()
        key = key - 2**32 if key >= 2**31 else key
        position += size
        if key > 0:
            auxv[key] = read_long(position)
            position += size
        if key <= 0:
            return auxv


def get_hz() -> int:
    """USER_HZ: the auxiliary vector's AT_CLKTCK, else getconf CLK_TCK, else 100."""
    hz = _auxv().get(_AT_CLKTCK, 0)
    if hz > 0:
        return hz
    try:  # ExecutingCommand.getFirstAnswer: the first line of the answer, "" when the command fails
        answer = subprocess.run(["getconf", "CLK_TCK"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        answer = ""
    return _parse_long(answer.partition("\n")[0], 100)


# ---------------------------------------------------------------- LinuxCentralProcessor


def _logical_processor_count() -> int:
    """The CPUs under /sys/devices/system/cpu, as udev and sysfs enumerate them; /proc/cpuinfo's
    processor lines when that fails; one as the failsafe."""
    try:
        count = sum(1 for name in os.listdir("/sys/devices/system/cpu") if _CPU_DIRECTORY.fullmatch(name))
    except OSError:
        count = 0
    if not count:
        count = sum(1 for line in _read_file(_CPUINFO) if line.strip().startswith("processor"))
    return count or 1


class CentralProcessor:
    """LinuxCentralProcessor."""

    def getLogicalProcessorCount(self) -> int:  # noqa: N802
        return _logical_processor_count()

    def getSystemCpuLoadTicks(self) -> list[int]:  # noqa: N802
        """The system's CPU time by TickType in milliseconds: the jiffies times 1000 over USER_HZ."""
        ticks = _cpu_stat_ticks()
        if sum(ticks) == 0:  # in rare cases /proc/stat reading fails: if so, try again
            ticks = _cpu_stat_ticks()
        hz = get_hz()
        if hz == 0:
            raise JavaError("/ by zero", "java.lang.ArithmeticException")
        return [tick * 1000 // hz for tick in ticks]


# ---------------------------------------------------------------- LinuxGlobalMemory


def _memory_size(text: str) -> int:
    """ParseUtil.parseDecimalMemorySizeToBinary: a count of kB, MB, ... as bytes."""
    match = _MEMORY_SIZE.fullmatch(text)
    if match is None:
        return 0
    scale = _MEMORY_SCALE.get(match[2].lower(), 0)
    return int(_parse_long(match[1])) * scale


def _read_mem_info() -> tuple[int, int]:
    """readMemInfo(): (available, total) bytes; without a MemAvailable line an estimate from the free, file-backed and reclaimable figures."""
    mem_free = active_file = inactive_file = s_reclaimable = mem_total = 0
    for line in _read_file(_MEMINFO):
        fields = _split_whitespace(line, 2)
        if len(fields) <= 1:
            continue
        if fields[0] == "MemTotal:":
            mem_total = _memory_size(fields[1])
        elif fields[0] == "MemAvailable:":
            return _memory_size(fields[1]), mem_total  # done
        elif fields[0] == "MemFree:":
            mem_free = _memory_size(fields[1])
        elif fields[0] == "Active(file):":
            active_file = _memory_size(fields[1])
        elif fields[0] == "Inactive(file):":
            inactive_file = _memory_size(fields[1])
        elif fields[0] == "SReclaimable:":
            s_reclaimable = _memory_size(fields[1])
    return mem_free + active_file + inactive_file + s_reclaimable, mem_total


class GlobalMemory:
    """LinuxGlobalMemory: the figures are read once and then answered."""

    def __init__(self) -> None:
        self._available, self._total = _read_mem_info()

    def getAvailable(self) -> int:  # noqa: N802
        return self._available

    def getTotal(self) -> int:  # noqa: N802
        return self._total


# ---------------------------------------------------------------- LinuxFileSystem


@dataclass(frozen=True)
class OSFileStore:
    """LinuxOSFileStore: what Server reads of it."""

    name: str
    volume: str
    mount: str
    type: str
    freeSpace: int
    usableSpace: int
    totalSpace: int

    def getName(self) -> str:  # noqa: N802
        return self.name

    def getMount(self) -> str:  # noqa: N802
        return self.mount

    def getType(self) -> str:  # noqa: N802
        return self.type

    def getUsableSpace(self) -> int:  # noqa: N802
        return self.usableSpace

    def getTotalSpace(self) -> int:  # noqa: N802
        return self.totalSpace


def _file_space(path: str) -> tuple[int, int]:
    """File.getTotalSpace() and File.getUsableSpace(): 0 when the path cannot be asked."""
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return 0, 0
    return usage.total, usage.free


def _glob_regex(glob: str) -> str:
    """sun.nio.fs.Globs.toRegexPattern on JDK 8 for the syntax oshi.properties uses: ** crosses
    directories, * and ? stay in one, a backslash escapes the next character.  OSHI's Linux
    patterns hold nothing else."""
    regex, index = ["^"], 0
    while index < len(glob):
        char = glob[index]
        index += 1
        if char == "\\":
            if index == len(glob):
                raise ValueError("No character to escape")
            regex.append(re.escape(glob[index]))
            index += 1
        elif char == "?":
            regex.append(".")
        elif char == "*":
            if index < len(glob) and glob[index] == "*":
                regex.append(".*")
                index += 1
            else:
                regex.append("[^/]*")
        else:
            regex.append(re.escape(char))
    regex.append("$")
    return "".join(regex)


_PATH_EXCLUDES = tuple(re.compile(_glob_regex(pattern)) for pattern in _LINUX_PATH_EXCLUDES)
_VOLUME_EXCLUDES = tuple(re.compile(_glob_regex(pattern)) for pattern in _LINUX_VOLUME_EXCLUDES)


def _is_file_store_excluded(path: str, volume: str) -> bool:
    """FileSystemUtil.isFileStoreExcluded with no include list configured: Paths.get()'s own text
    (a repeated slash is one) against the exclude patterns."""
    return _matches(path, _PATH_EXCLUDES) or _matches(volume, _VOLUME_EXCLUDES)


def _matches(name: str, patterns: tuple) -> bool:
    text = re.sub(r"/{2,}", "/", name)
    return any(pattern.fullmatch(text) for pattern in patterns)


def _file_store_matching(name_to_match: str | None, local_only: bool) -> list[OSFileStore]:
    """LinuxFileSystem.getFileStoreMatching over /proc/mounts."""
    stores: list[OSFileStore] = []
    # As reported in fstab(5) manpage, struct is: volume name; path with spaces escaped as \040; fs type; mount options; ...
    for mount in _read_file(_MOUNTS):
        split = mount.split(" ")
        if len(split) < 6:
            continue
        volume = split[0].replace("\\040", " ")
        name = volume
        path = split[1].replace("\\040", " ")
        if path == "/":
            name = "/"
        fs_type = split[2]
        # Skip non-local drives if requested, and exclude pseudo file systems
        if local_only and fs_type in NETWORK_FS_TYPES:
            continue
        if path != "/" and (fs_type in PSEUDO_FS_TYPES or _is_file_store_excluded(path, volume)):
            continue
        if name_to_match is not None and name_to_match != name:  # if only updating for one name, skip others
            continue
        total = usable = free = 0
        try:  # LibC.statvfs; its units are fragments
            vfs = os.statvfs(path)
            total = vfs.f_blocks * vfs.f_frsize
            usable = vfs.f_bavail * vfs.f_frsize
            free = vfs.f_bfree * vfs.f_frsize
        except OSError:
            pass  # failed to get information to use statvfs
        if total == 0:  # If native methods failed use JVM methods
            total, usable = _file_space(path)
        stores.append(OSFileStore(name, volume, path, fs_type, free, usable, total))
    return stores


class FileSystem:
    """LinuxFileSystem."""

    def getFileStores(self, local_only: bool = False) -> list[OSFileStore]:  # noqa: N802
        return _file_store_matching(None, local_only)


# ---------------------------------------------------------------- SystemInfo


class HardwareAbstractionLayer:
    def getProcessor(self) -> CentralProcessor:  # noqa: N802
        return CentralProcessor()

    def getMemory(self) -> GlobalMemory:  # noqa: N802
        return GlobalMemory()


class OperatingSystem:
    def getFileSystem(self) -> FileSystem:  # noqa: N802
        return FileSystem()


class SystemInfo:
    """oshi.SystemInfo: the hardware and the operating system of the host."""

    def getHardware(self) -> HardwareAbstractionLayer:  # noqa: N802
        return HardwareAbstractionLayer()

    def getOperatingSystem(self) -> OperatingSystem:  # noqa: N802
        return OperatingSystem()
