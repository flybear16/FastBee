"""java.util.HashMap iterates by bucket and, inside a bucket, as the entries came; but merge, which
Collectors.toMap feeds on JDK 8, puts a new entry at the head of its bucket and grows the table at
the next insert after three quarters of it, where put appends and grows right after it.  The
port's two orders are compared with the JDK 8's over the model keys of a product and random ones
(tests/oracle/HashMapOrderOracle.java)."""

from __future__ import annotations

import random
import subprocess
from pathlib import Path

import pytest

from fastbee.web.jackson import java_hash_order, java_merge_order

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"

PRODUCT_55 = [
    "co2",
    "temperature",
    "humidity",
    "switch",
    "gear",
    "light_color",
    "message",
    "height_temperature",
    "exception",
    "light_level",
    "color",
    "device",
    "group",
    "irc",
    "status",
]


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
            str(ORACLE / "HashMapOrderOracle.java"),
        ],
        check=True,
        capture_output=True,
    )
    return str(ORACLE)


def jdk_orders(compiled: str, groups: list[list[str]]) -> list[tuple[list[str], list[str]]]:
    text = "".join("\t".join(group) + "\n" for group in groups)
    run = subprocess.run(
        [str(JDK / "java"), "-cp", compiled, "HashMapOrderOracle"],
        input=text,
        capture_output=True,
        text=True,
        check=True,
    )
    blocks = run.stdout.split("\n\n")
    return [
        (blocks[2 * i].rstrip("\n").split("\n"), blocks[2 * i + 1].rstrip("\n").split("\n"))
        for i in range(len(groups))
    ]


def test_both_orders_are_the_jdk_s_for_a_product_and_random_key_sets(compiled):
    rng = random.Random(11)
    groups = [PRODUCT_55, PRODUCT_55[:14], list(reversed(PRODUCT_55))]
    groups += [[f"k{rng.randrange(10**6)}_{i}" for i in range(rng.randrange(1, 200))] for _ in range(120)]
    # put grows after the insert that passes three quarters of the table, merge at the next insert
    # after it: around the 12th, 13th, 24th, 25th, 48th and 49th keys the two tables differ in size
    groups += [
        [f"edge{size}_{i}" for i in range(size)]
        for size in (1, 11, 12, 13, 14, 23, 24, 25, 26, 47, 48, 49, 50, 96, 97, 98)
    ]
    for group, (put, merged) in zip(groups, jdk_orders(compiled, groups), strict=True):
        assert java_hash_order(group) == put, group
        assert java_merge_order(group) == merged, group


def test_merge_reverses_a_bucket_the_way_the_jdk_does():
    # gear, group and status share a bucket of the 32-table: gear and group came before the growth,
    # group last, and status went to the head of it after the growth
    assert java_hash_order(PRODUCT_55)[-3:] == ["gear", "group", "status"]
    assert java_merge_order(PRODUCT_55)[-3:] == ["status", "group", "gear"]
