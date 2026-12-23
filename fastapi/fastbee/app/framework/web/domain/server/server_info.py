"""Server.copyTo() and Server.convertFileSize() (com.fastbee.framework.web.domain.Server): what the
generated bean needs beyond its accessors.  The host is read through OSHI (fastbee.oshi) and the
runtime through runtime.py."""

from __future__ import annotations

import struct
import time
from decimal import ROUND_HALF_UP, Decimal

from fastbee.app.common.utils import arith
from fastbee.app.common.utils.ip import ip_utils
from fastbee.app.framework.web.domain.server import runtime
from fastbee.app.framework.web.domain.server.sys_file import SysFile
from fastbee.oshi.linux import IDLE, IOWAIT, IRQ, NICE, SOFTIRQ, STEAL, SYSTEM, USER, SystemInfo

OSHI_WAIT_SECOND = 1000


def copy_to(server) -> None:
    """copyTo(): the CPU, the memory, the runtime, the host and its disks, in that order."""
    si = SystemInfo()
    hal = si.getHardware()
    _set_cpu_info(server, hal.getProcessor())
    _set_mem_info(server, hal.getMemory())
    _set_sys_info(server)
    _set_jvm_info(server)
    _set_sys_files(server, si.getOperatingSystem())


def convert_file_size(size: int) -> str:
    """convertFileSize(): a byte count as "914.8 GB", "6.1 MB", "512.0 KB" or "123 B".  Java casts
    to float and divides by a power of two, which is exact, then rounds half up."""
    kb = 1024
    mb = kb * 1024
    gb = mb * 1024
    if size >= gb:
        return _format(1, _float(size) / gb) + " GB"
    if size >= mb:
        f = _float(size) / mb
        return _format(0 if f > 100 else 1, f) + " MB"
    if size >= kb:
        f = _float(size) / kb
        return _format(0 if f > 100 else 1, f) + " KB"
    return f"{size} B"


def _float(size: int) -> float:
    """(float) size: the nearest single-precision value, as an exact double."""
    return struct.unpack("<f", struct.pack("<f", size))[0]


def _format(precision: int, value: float) -> str:
    """String.format("%.<precision>f", floatValue) on JDK 8: the float's exact decimal expansion
    rounded half up (Python's own formatting rounds the double the same way for these values, but
    not for one that sits on a tie)."""
    rounded = Decimal(value).quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
    return f"{rounded:.{precision}f}"


def _set_cpu_info(server, processor) -> None:
    prev_ticks = processor.getSystemCpuLoadTicks()
    time.sleep(OSHI_WAIT_SECOND / 1000)  # Util.sleep(OSHI_WAIT_SECOND)
    ticks = processor.getSystemCpuLoadTicks()
    nice = ticks[NICE] - prev_ticks[NICE]
    irq = ticks[IRQ] - prev_ticks[IRQ]
    softirq = ticks[SOFTIRQ] - prev_ticks[SOFTIRQ]
    steal = ticks[STEAL] - prev_ticks[STEAL]
    c_sys = ticks[SYSTEM] - prev_ticks[SYSTEM]
    user = ticks[USER] - prev_ticks[USER]
    iowait = ticks[IOWAIT] - prev_ticks[IOWAIT]
    idle = ticks[IDLE] - prev_ticks[IDLE]
    total_cpu = user + nice + c_sys + idle + iowait + irq + softirq + steal
    cpu = server.cpu
    cpu.cpuNum = processor.getLogicalProcessorCount()
    cpu.total = total_cpu
    cpu.sys = c_sys
    cpu.used = user
    cpu.wait = iowait
    cpu.free = idle


def _set_mem_info(server, memory) -> None:
    server.mem.total = memory.getTotal()
    server.mem.used = memory.getTotal() - memory.getAvailable()
    server.mem.free = memory.getAvailable()


def _set_sys_info(server) -> None:
    host = server.sys
    host.computerName = ip_utils.getHostName()
    host.computerIp = ip_utils.getHostIp()
    host.osName = runtime.system_property("os.name")
    host.osArch = runtime.system_property("os.arch")
    host.userDir = runtime.system_property("user.dir")


def _set_jvm_info(server) -> None:
    jvm = server.jvm
    jvm.total = runtime.total_memory()
    jvm.max = runtime.max_memory()
    jvm.free = runtime.free_memory()
    jvm.version = runtime.version()
    jvm.home = runtime.home()


def _set_sys_files(server, operating_system) -> None:
    sys_files = server.sysFiles
    for store in operating_system.getFileSystem().getFileStores():
        free = store.getUsableSpace()
        total = store.getTotalSpace()
        used = total - free
        sys_file = SysFile()
        sys_file.dirName = store.getMount()
        sys_file.sysTypeName = store.getType()
        sys_file.typeName = store.getName()
        sys_file.total = convert_file_size(total)
        sys_file.free = convert_file_size(free)
        sys_file.used = convert_file_size(used)
        sys_file.usage = arith.mul(arith.div(used, total, 4), 100)
        sys_files.append(sys_file)
