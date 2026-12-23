"""The server monitor against the backend's own libraries: Server.copyTo() reads the host through
OSHI here and through OSHI there (tests/oracle/ServerOracle.java, a second apart on the same
machine), and convertFileSize() is compared with the compiled Server (FileSizeOracle)."""

from __future__ import annotations

import json
import platform
import re

from fastbee.app.common.utils.ip import ip_utils
from fastbee.app.framework.web.domain.server import Server, runtime
from fastbee.app.framework.web.domain.server.server_info import convert_file_size, copy_to
from fastbee.oshi.linux import SystemInfo, get_hz
from fastbee.web.jackson import dumps
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

KB, MB, GB = 1024, 1024**2, 1024**3


def oracle() -> tuple[dict[str, str], list[list[str]]]:
    """The readings of the JDK program: its scalar lines, and its file stores."""
    scalars, stores = {}, []
    for line in jdk_oracle.run("ServerOracle").splitlines():
        if not re.match(r"^[A-Za-z][A-Za-z0-9_.]*=", line):  # OSHI's own logging starts with a time
            continue
        name, _, value = line.partition("=")
        if name == "fs":
            stores.append(value.split("|"))
        else:
            scalars[name] = value
    return scalars, stores


def numbers(text: str) -> list[int]:
    return [int(value) for value in text.strip("[]").split(", ")]


def test_the_host_reads_the_same_through_both_libraries():
    expected, stores = oracle()
    processor = SystemInfo().getHardware().getProcessor()
    memory = SystemInfo().getHardware().getMemory()
    assert processor.getLogicalProcessorCount() == int(expected["cpuNum"])
    # counters in milliseconds since boot: a few seconds apart, never behind
    jdk = numbers(expected["ticks"])
    now = processor.getSystemCpuLoadTicks()
    assert len(now) == 8
    for mine, theirs in zip(now, jdk):
        assert theirs <= mine <= theirs + 300_000
    assert memory.getTotal() == int(expected["memTotal"])
    assert (
        abs(memory.getAvailable() - int(expected["memAvailable"])) < GB
    )  # however busy the machine got since
    mine = [
        (s.mount, s.type, s.name, s.usableSpace, s.totalSpace)
        for s in SystemInfo().getOperatingSystem().getFileSystem().getFileStores()
    ]
    assert [store[:3] for store in mine] == [tuple(store[:3]) for store in stores]
    for (name, mount, kind, usable, total), theirs in zip(mine, stores):
        assert abs(usable - int(theirs[3])) < GB and abs(total - int(theirs[4])) < GB, (name, mount, kind)
    assert ip_utils.getHostName() == expected["hostName"]
    assert ip_utils.getHostIp() == expected["hostIp"]
    assert runtime.system_property("os.name") == expected["os.name"]
    assert runtime.system_property("os.arch") == expected["os.arch"]
    assert runtime.system_property("user.dir") == expected["user.dir"]


def test_the_tick_rate_is_the_auxiliary_vector_s_clock():
    hz = get_hz()
    assert hz == 100  # this machine's USER_HZ; any other value would be read the same way
    with open("/proc/stat", encoding="utf-8") as handle:
        jiffies = [int(value) for value in handle.readline().split()[1:9]]
    processor = SystemInfo().getHardware().getProcessor()
    now = processor.getSystemCpuLoadTicks()
    for mine, raw in zip(now, jiffies):  # the counters are multiples of 1000 / hz milliseconds
        assert mine % (1000 // hz) == 0 and mine >= raw * 1000 // hz


def test_copy_to_fills_the_bean_the_way_the_java_backend_does(monkeypatch):
    mib = 1024**2
    monkeypatch.setattr(runtime, "total_memory", lambda: 300 * mib)
    monkeypatch.setattr(runtime, "max_memory", lambda: 1024 * mib)
    monkeypatch.setattr(runtime, "free_memory", lambda: 100 * mib)
    monkeypatch.setattr(runtime, "version", lambda: "3.12.3")
    monkeypatch.setattr(runtime, "home", lambda: "/opt/python/bin")
    monkeypatch.setattr(
        runtime,
        "system_property",
        lambda name: {"os.name": "Linux", "os.arch": "amd64", "user.dir": "/srv/app"}[name],
    )
    monkeypatch.setattr(ip_utils, "getHostName", lambda: "host-1")
    monkeypatch.setattr(ip_utils, "getHostIp", lambda: "10.0.0.8")
    server = Server()
    copy_to(server)
    assert dumps(server).startswith('{"cpu":{"cpuNum":')  # it serializes, in the recorded order
    assert server.cpu.cpuNum >= 1
    assert server.cpu.total >= 100  # Arith.round(totalCpu * 100, 2): a whole number of jiffies times 100
    assert server.cpu.total % 100 == 0
    assert abs(server.mem.total - server.mem.used - server.mem.free) < 0.02  # each rounded to 2 decimals
    assert json.loads(dumps(server.sys)) == {
        "computerName": "host-1",
        "computerIp": "10.0.0.8",
        "userDir": "/srv/app",
        "osName": "Linux",
        "osArch": "amd64",
    }
    # the runtime section is this process's: what runtime.py reads, in the units the getters answer
    assert (server.jvm.total, server.jvm.max, server.jvm.free, server.jvm.used) == (
        300.0,
        1024.0,
        100.0,
        200.0,
    )
    assert server.jvm.usage == 66.67  # mul(div(200, 300, 4), 100)
    assert (server.jvm.version, server.jvm.home) == ("3.12.3", "/opt/python/bin")
    assert server.sysFiles, "the root file system is always listed"
    root = server.sysFiles[0]
    assert root.dirName == "/" and root.typeName == "/"
    assert re.fullmatch(r"[\d.]+ [KMG]B|\d+ B", root.total)
    assert server.convertFileSize(GB) == "1.0 GB" == convert_file_size(GB)


def test_the_runtime_readings_are_this_process_s():
    total, free, top = runtime.total_memory(), runtime.free_memory(), runtime.max_memory()
    assert 0 < free <= total <= top
    assert runtime.version() == platform.python_version()
    assert runtime.home() and runtime.system_property("user.dir") == __import__("os").getcwd()
    assert runtime.system_property("os.arch") and runtime.system_property("os.name")


SIZES = [
    0,
    1,
    KB - 1,
    KB,
    KB + 1,
    100 * KB,
    100 * KB + 512,
    101 * KB,
    MB - 1,
    MB,
    MB + 1,
    100 * MB,
    100 * MB + MB // 2,
    101 * MB,
    GB - 1,
    GB,
    GB + 1,
    914 * GB + GB // 2,
    982240026624,
    1124999168,
    1118560256,
    203923300352,
    2**40,
    2**53 - 1,
    2**63 - 1,
    9 * GB + (GB // 2) - 1,
    9 * GB + GB // 2,  # float rounding before the .5
    KB + 50,
    KB + 51,  # 1.05 KB: the float of it is below the tie, the next above it
    MB + 52428,
    MB + 52429,  # 1.05 MB the same way
]


def test_convert_file_size_rounds_like_the_compiled_server():
    lines = jdk_oracle.run("FileSizeOracle", "".join(f"{size}\n" for size in SIZES + [-1, -KB])).splitlines()
    assert [convert_file_size(size) for size in SIZES + [-1, -KB]] == lines


def test_input_args_lists_the_interpreter_s_options_and_never_the_program_s(monkeypatch):
    sys = __import__("sys")
    monkeypatch.setattr(
        sys,
        "orig_argv",
        ["/bin/python", "-X", "dev", "-u", "fastbee-server", "--password=secret"],
        raising=False,
    )
    assert Server().jvm.inputArgs == "['-X', 'dev', '-u']"
    monkeypatch.setattr(
        sys, "orig_argv", ["/bin/python", "fastbee-server", "--spring.redis.password=secret"], raising=False
    )
    assert Server().jvm.inputArgs == "[]"  # what the Java value never held, this one must not either
