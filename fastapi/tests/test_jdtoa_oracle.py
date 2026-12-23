"""Double.toString and Float.toString must read as JDK 8 writes them, value by value.

The oracle is tests/oracle/FloatToStringOracle.java on the local JDK 8: it prints the text for
the bit patterns this test sends.  The patterns cover every exponent with a few significands and
the sign bit both ways, every double and float close to a power of ten, small integers, powers
of two with their neighbours, and a fixed random sample.
"""

from __future__ import annotations

import math
import random
import struct
import subprocess
from pathlib import Path

import pytest

from fastbee.web import jdtoa

ROOT = Path(__file__).resolve().parent.parent
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"

pytestmark = pytest.mark.skipif(not (JDK / "java").exists(), reason="needs JDK 8")

DOUBLE, FLOAT = "D", "F"


def java(patterns: list[tuple[str, int]]) -> list[str]:
    source = ORACLE / "FloatToStringOracle.java"
    compiled = ORACLE / "FloatToStringOracle.class"
    if not compiled.exists() or compiled.stat().st_mtime < source.stat().st_mtime:
        subprocess.run([str(JDK / "javac"), "-encoding", "UTF-8", "-d", str(ORACLE), str(source)], check=True)
    run = subprocess.run(
        [str(JDK / "java"), "-cp", str(ORACLE), "FloatToStringOracle"],
        input="".join(f"{kind} {bits:x}\n" for kind, bits in patterns),
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    lines = run.stdout.splitlines()
    assert len(lines) == len(patterns), (
        f"the oracle answered {len(lines)} of {len(patterns)} patterns: {run.stderr[-500:]}"
    )
    return lines


def around(value: float, steps: int) -> list[float]:
    """The value and its ``steps`` neighbours on both sides."""
    out, current = [], value
    for _ in range(steps):
        current = math.nextafter(current, -math.inf)
        out.append(current)
    out.append(value)
    current = value
    for _ in range(steps):
        current = math.nextafter(current, math.inf)
        out.append(current)
    return out


def around_bits(bits: int, steps: int, width: int) -> list[int]:
    """The pattern and its ``steps`` neighbours on both sides, below the sign bit."""
    sign = 1 << (width - 1)
    low = max(0, (bits & (sign - 1)) - steps)
    return [sign | (n & (sign - 1)) for n in range(low, (bits & (sign - 1)) + steps + 1)]


def decimal_values(rng: random.Random, low: int, high: int, steps: int) -> list[float]:
    """Integers, powers of two and their neighbours, and values around powers of ten."""
    values = [float(n) for n in range(1, 3000)]
    values += [v for n in range(1, 64) for v in around(float(2**n), 1)] if low < -100 else []
    for power in range(low, high):
        try:
            base = float(f"1e{power}")
        except OverflowError:
            continue
        if not math.isfinite(base):
            continue
        values += around(base, steps)
        for scale in ("1.5", "3", "7", "9"):
            values.append(float(f"{scale}e{power}"))
        values.append(float(f"{rng.randint(1, 999999)}e{power}"))
    return [value for value in values if math.isfinite(value)]


def double_patterns(rng: random.Random) -> list[tuple[str, int]]:
    patterns = []
    for exponent in range(0x7FF):  # every finite exponent, denormals included
        for fraction in (0, 1, 2, 3, 1 << 51, (1 << 52) - 1, rng.getrandbits(52), rng.getrandbits(52)):
            patterns += [(DOUBLE, exponent << 52 | fraction), (DOUBLE, 1 << 63 | exponent << 52 | fraction)]
    patterns += [(DOUBLE, rng.getrandbits(64)) for _ in range(30000)]
    finite = [pattern for pattern in patterns if (pattern[1] >> 52) & 0x7FF != 0x7FF]
    for value in decimal_values(rng, -323, 309, 3):
        bits = struct.unpack("<Q", struct.pack("<d", value))[0]
        finite += [(DOUBLE, n) for n in around_bits(bits, 0, 64)]
        finite += [(DOUBLE, n) for n in around_bits(1 << 63 | bits, 0, 64)]
    return finite


def float_patterns(rng: random.Random) -> list[tuple[str, int]]:
    patterns = []
    for exponent in range(0xFF):
        for fraction in (0, 1, 2, 3, 1 << 22, (1 << 23) - 1, rng.getrandbits(23), rng.getrandbits(23)):
            patterns += [(FLOAT, exponent << 23 | fraction), (FLOAT, 1 << 31 | exponent << 23 | fraction)]
    patterns += [(FLOAT, rng.getrandbits(32)) for _ in range(30000)]
    finite = [pattern for pattern in patterns if (pattern[1] >> 23) & 0xFF != 0xFF]
    for value in decimal_values(rng, -45, 39, 0):
        try:
            bits = struct.unpack("<I", struct.pack("<f", value))[0]
        except OverflowError:  # beyond the float range
            continue
        finite += [(FLOAT, n) for n in around_bits(bits, 2, 32)]
        finite += [(FLOAT, n) for n in around_bits(1 << 31 | bits, 2, 32)]
    return finite


@pytest.mark.parametrize("single, patterns", [(False, double_patterns), (True, float_patterns)])
def test_every_pattern_prints_as_the_jdk_prints_it(single, patterns):
    cases = patterns(random.Random(20261220))
    expected = java(cases)
    unpack = (
        (lambda bits: struct.unpack("<f", struct.pack("<I", bits))[0])
        if single
        else (lambda bits: struct.unpack("<d", struct.pack("<Q", bits))[0])
    )
    text = jdtoa.java_float if single else jdtoa.java_double
    wrong = [
        (bits, theirs, mine)
        for (_, bits), theirs in zip(cases, expected)
        if (mine := text(unpack(bits))) != theirs
    ]
    for bits, theirs, mine in wrong[:20]:
        print(f"{'F' if single else 'D'} {bits:x}: java {theirs} ours {mine}")
    assert not wrong, f"{len(wrong)} of {len(cases)} patterns differ"
