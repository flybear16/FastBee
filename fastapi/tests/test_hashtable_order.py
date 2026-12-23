"""java.util.Properties iterates in its Hashtable's order.  The port's order is compared with the
JDK 8's over the key sets a Redis INFO reply produces and random ones (tests/oracle/HashtableOrderOracle.java)."""

from __future__ import annotations

import random
import subprocess
from pathlib import Path

import pytest

from fastbee.web.jackson import hashtable_order

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"


@pytest.fixture(scope="session")
def compiled():
    if not (JDK / "javac").exists():
        pytest.skip("JDK 8 is not installed")
    subprocess.run(
        [
            str(JDK / "javac"),
            "-encoding",
            "UTF-8",
            "-nowarn",
            "-d",
            str(ORACLE),
            str(ORACLE / "HashtableOrderOracle.java"),
        ],
        check=True,
        capture_output=True,
    )
    return str(ORACLE)


def jdk_orders(compiled: str, groups: list[list[str]]) -> list[list[str]]:
    text = "".join("".join(f"{key}\n" for key in group) + "\n" for group in groups)
    run = subprocess.run(
        [str(JDK / "java"), "-cp", compiled, "HashtableOrderOracle"],
        input=text,
        capture_output=True,
        text=True,
        check=True,
    )
    return [block.split("\n") if block else [] for block in run.stdout.rstrip("\n").split("\n\n")]


def test_the_order_is_the_jdk_s_for_info_keys_and_random_ones(compiled):
    info = [
        "# Server",
        "redis_version:7.0.15",
        "redis_git_sha1:00000000",
        "redis_git_dirty:0",
        "redis_build_id:x",
        "redis_mode:standalone",
        "os:Linux 6.17.0-20-generic x86_64",
        "arch_bits:64",
        "multiplexing_api:epoll",
        "atomicvar_api:atomic-builtins",
        "process_id:2754853",
        "run_id:x",
        "tcp_port:6380",
        "server_time_usec:x",
        "uptime_in_seconds:123456",
        "uptime_in_days:1",
        "hz:10",
        "configured_hz:10",
        "lru_clock:x",
        "executable:/usr/bin/redis-server",
        "config_file:",
        "io_threads_active:0",
        "listener0:name=tcp,bind=,port=6380",
        "db0:keys=12,expires=0,avg_ttl=0",
    ]
    keys = [line.split(":")[0] for line in info if not line.startswith("#") and ":" in line]
    commands = (
        "get",
        "set",
        "keys",
        "hgetall",
        "expire",
        "del",
        "info",
        "client|setinfo",
        "hello",
        "ping",
        "auth",
        "select",
        "dbsize",
        "evalsha",
        "multi",
        "exec",
        "incrby",
        "smembers",
        "ttl",
    )
    groups = [keys, [f"cmdstat_{name}" for name in commands]]
    rng = random.Random(7)
    groups += [[f"k{rng.randrange(10**6)}_{i}" for i in range(rng.randrange(1, 300))] for _ in range(80)]
    # a table grows before the put that would pass three quarters of it: at exactly 8, 17, 35... keys it has not grown
    groups += [
        [f"edge{size}_{i}" for i in range(size)] for size in (7, 8, 9, 16, 17, 18, 34, 35, 36, 70, 71, 72)
    ]
    groups += [
        ["dup_a", "dup_b", "dup_c", "dup_b", "dup_d", "dup_a", "dup_e"]
    ]  # put over an existing key: the place stays
    for group, expected in zip(groups, jdk_orders(compiled, groups)):
        assert hashtable_order(group) == expected
