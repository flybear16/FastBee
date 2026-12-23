"""What com.fastbee.framework.web.domain.Server reads from the JVM: Runtime.getRuntime() and three
java.* properties.  This replica runs on Python, so there is no heap to measure.  The three memory
figures are the process's own, as /proc/self/status counts them, and version and home are the
interpreter's.

    total  VmRSS, the bytes resident now
    free   RssFile, the resident bytes backed by files (mapped code and libraries), which the
           kernel reclaims under pressure; used = total - free is then the anonymous memory
    max    the bytes the process may occupy: its cgroup's memory limit, else the host's MemTotal
"""

from __future__ import annotations

import os
import platform
import sys

_PROC_STATUS = "/proc/self/status"
_PROC_CGROUP = "/proc/self/cgroup"
_CGROUP_ROOT = "/sys/fs/cgroup"
_MEMINFO = "/proc/meminfo"

# System.getProperty("os.arch"): the JDK's names for the machines uname reports
_ARCHITECTURES = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "i386": "x86",
    "i486": "x86",
    "i586": "x86",
    "i686": "x86",
    "aarch64": "aarch64",
    "armv7l": "arm",
    "armv8l": "arm",
    "ppc64le": "ppc64le",
    "ppc64": "ppc64",
    "riscv64": "riscv64",
    "s390x": "s390x",
    "loongarch64": "loongarch64",
    "mips": "mips",
    "mips64": "mips64",
}


def _status_kb(name: str) -> int:
    """A "name:  1234 kB" line of /proc/self/status as bytes; 0 without the line."""
    try:
        with open(_PROC_STATUS, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(name + ":"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def _mem_total() -> int:
    try:
        with open(_MEMINFO, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def _read_number(path: str) -> int | None:
    """A cgroup limit file: the number it holds, None when there is no limit or no file."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError:
        return None
    if text == "max":  # cgroup v2 without a limit
        return None
    try:
        limit = int(text)
    except ValueError:
        return None
    return None if limit >= 2**50 else limit  # cgroup v1 without a limit answers a near-Long.MAX_VALUE


def _cgroup_limit() -> int | None:
    """The memory limit of the process's own cgroup, v2 then v1, looking up the tree when its own
    level sets none."""
    try:
        with open(_PROC_CGROUP, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    for line in lines:
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hierarchy, controllers, path = parts
        if not controllers and hierarchy == "0":  # the unified hierarchy
            names = ["memory.max"]
        elif "memory" in controllers.split(","):
            path = "/memory" + path
            names = ["memory.limit_in_bytes"]
        else:
            continue
        while True:
            for name in names:
                limit = _read_number(_CGROUP_ROOT + path + "/" + name)
                if limit is not None:
                    return limit
            if path in ("", "/", "/memory"):
                return None
            path = path.rsplit("/", 1)[0]
    return None


def total_memory() -> int:
    """Runtime.totalMemory()."""
    return _status_kb("VmRSS")


def max_memory() -> int:
    """Runtime.maxMemory()."""
    return _cgroup_limit() or _mem_total()


def free_memory() -> int:
    """Runtime.freeMemory()."""
    return _status_kb("RssFile")


def version() -> str:
    """java.version."""
    return platform.python_version()


def home() -> str:
    """java.home: the directory the interpreter's binary sits in."""
    return os.path.dirname(os.path.abspath(sys.executable)) or None


def system_property(name: str) -> str | None:
    """System.getProperty for the three properties Server reads, as the JDK spells them."""
    if name == "user.dir":
        return os.getcwd()
    if name == "os.name":
        system = platform.system()
        return {"Darwin": "Mac OS X", "Windows": f"Windows {platform.release()}"}.get(system, system) or None
    if name == "os.arch":
        machine = platform.machine()
        return _ARCHITECTURES.get(machine.lower(), machine) or None
    return None
