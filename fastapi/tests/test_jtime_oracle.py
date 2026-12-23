"""java.time LocalDateTime parsing must fail and succeed exactly as JDK 8 does, text by text.

The oracle is tests/oracle/JTimeOracle.java on the local JDK 8: LocalDateTime.parse(text) and
LocalDateTime.parse(text, DateTimeFormatter.ofPattern(pattern)).  The texts cover the ISO form
field by field, each field at its limits, and the patterns the JSON reader supports.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from fastbee.web import jtime

ROOT = Path(__file__).resolve().parent.parent
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ISO = "-"

pytestmark = pytest.mark.skipif(not (JDK / "java").exists(), reason="needs JDK 8")


def java(cases: list[tuple[str, str]]) -> list[str]:
    source = ORACLE / "JTimeOracle.java"
    compiled = ORACLE / "JTimeOracle.class"
    if not compiled.exists() or compiled.stat().st_mtime < source.stat().st_mtime:
        subprocess.run([str(JDK / "javac"), "-encoding", "UTF-8", "-d", str(ORACLE), str(source)], check=True)
    run = subprocess.run(
        [str(JDK / "java"), "-cp", str(ORACLE), "JTimeOracle"],
        input="".join(f"{pattern}\t{text}\n" for pattern, text in cases),
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    lines = run.stdout.splitlines()
    assert len(lines) == len(cases), (
        f"the oracle answered {len(lines)} of {len(cases)} cases: {run.stderr[-500:]}"
    )
    return lines


def ours(pattern: str, text: str) -> str:
    try:
        value = jtime.parse_local_date_time(text, None if pattern == ISO else pattern)
    except jtime.JTimeError as error:
        return "EX " + error.args[0]
    except ValueError as error:
        return "OTHER " + str(error)
    return "OK " + jtime._date_text(value.date()) + "T" + jtime._time_text(value.time())


def unordered_fields(line: str) -> str:
    """The leftover fields java.time prints come from a HashMap: their order is not fixed."""

    def sort(match: re.Match) -> str:
        return "{" + ", ".join(sorted(match[1].split(", "))) + "}"

    return re.sub(r"\{([^{}]*)\}", sort, line)


def same(theirs: str, mine: str) -> bool:
    """A datetime holds microseconds, so java.time's ninth digit is not compared, and a date
    outside the years 1..9999 has no datetime at all."""
    if "Unable to obtain LocalDateTime" in theirs:
        mine, theirs = unordered_fields(mine), unordered_fields(theirs)
    if "date outside the years 1..9999" in mine:
        year = re.match(r"OK ([+-]?\d+)-", theirs) or re.search(r"resolved to ([+-]?\d+)-", theirs)
        return year is not None and not 1 <= int(year[1]) <= 9999
    if theirs.startswith("OK "):
        theirs = re.sub(r"\.(\d{6})\d{3}$", r".\1", theirs)
        theirs = re.sub(r"\.000000$", "", theirs)
        theirs = re.sub(r"(T\d\d:\d\d):00$", r"\1", theirs)  # zero seconds print only with a fraction
        theirs = re.sub(r"\.(\d{3})000$", r".\1", theirs)
    return mine == theirs


def iso_texts() -> list[str]:
    texts = [
        "2024-05-01T10:30:00",
        "2024-05-01T10:30",
        "2024-05-01t10:30",
        "2024-05-01T10:30:00.5",
        "2024-05-01T10:30:00.123",
        "2024-05-01T10:30:00.123456",
        "2024-05-01T10:30:00.123456789",
        "2024-05-01T10:30:00.1234567890",
        "2024-05-01T10:30.",
        "2024-05-01T10:30:00.",
        "2024-05-01T10:30:",
        "2024-05-01T10:3",
        "2024-05-01T10",
        "2024-05-01T",
        "2024-05-01",
        "2024-05-01T10:30:00Z",
        "2024-05-01T10:30:00+08:00",
        "2024-05-01T10:30:00 ",
        " 2024-05-01T10:30:00",
        " 2024-05-01T10:30:00 ",
        "2024-05-01T24:00:00",
        "2024-05-01T24:00:01",
        "2024-05-01T24:01:00",
        "2024-05-01T23:59:59",
        "2024-05-01T25:00:00",
        "2024-05-01T10:60:00",
        "2024-05-01T10:30:60",
        "2024-05-01T10:30:61",
        "",
        " ",
        "null",
        "abc",
        "x",
        "2024",
        "2024-",
        "2024-0",
        "2024-05",
        "2024-05-0",
        "2024/05/01T10:30:00",
        "2024-05-01 10:30:00",
        "2024-05-01X10:30:00",
        "2024-05-01T10-30-00",
        "2024-05-01T10:30-00",
        "2024-05-01T1030",
        "20240501T103000",
        "2024-5-1T1:3:0",
        "2024-05-01T10:30:00.123456x",
        "2024-05-01T10:30:00Z",
        "2024-05-01T10:30:00z",
        "2024-05-01T10:30:00z",
        "x" * 65 + "-05-01T10:30:00",
        "2024-05-01T10:30:00.000000000",
        "2024-05-01T10:30:00.000000001",
    ]
    for year in [
        "0000",
        "0001",
        "0099",
        "0100",
        "0999",
        "1000",
        "9999",
        "10000",
        "+10000",
        "99999",
        "-0001",
        "-0000",
        "+2024",
        "+0024",
        "-1",
        "-5",
        "-1000",
        "-10000",
        "32768",
        "2147483648",
        "9223372036854775808",
        "999999999",
        "1000000000",
        "9999999999",
        "99999999999",
        "0",
        "1",
        "12",
        "123",
        "２024",
        "++2024",
        "--2024",
        "+-2024",
        "-+2024",
        "2024 ",
        " 2024",
    ]:
        texts.append(f"{year}-05-01T10:30:00")
    for month in [
        "00",
        "01",
        "02",
        "03",
        "04",
        "06",
        "09",
        "11",
        "12",
        "13",
        "99",
        "1",
        "111",
        "",
        "0x",
        "1 ",
        "٣",
    ]:
        for day in ["00", "01", "28", "29", "30", "31", "32", "99", "1"]:
            texts.append(f"2024-{month}-{day}T00:00:00")
    for year in ["1900", "2000", "2023", "2024", "2100", "2400", "1600", "1582", "1500", "0200", "0400"]:
        texts.append(f"{year}-02-29T00:00:00")
    for hour in ["00", "01", "09", "23", "24", "25", "99", "0", "000", "", "x"]:
        texts.append(f"2024-05-01T{hour}:00:00")
    for minute in ["00", "59", "60", "99", "5", "", "x"]:
        texts.append(f"2024-05-01T10:{minute}:00")
    for hour in ["10", "24"]:
        for second in ["00", "59", "60", "61", "99", "5", ""]:
            texts.append(f"2024-05-01T{hour}:00:{second}")
    for fraction in [
        "",
        ".",
        ".0",
        ".5",
        ".123",
        ".123456",
        ".123456789",
        ".1234567890",
        ".000000001",
        ".x",
        ".0000000001",
        ".000",
        ".100",
        ".10",
        ".1",
        ".120",
        ".120000",
        ".1234567",
        ".0.0",
    ]:
        texts.append(f"2024-05-01T10:30:00{fraction}")
    return texts


PATTERN_CASES = {
    "yyyy-MM-dd HH:mm:ss": [
        "2024-05-01 10:30:00",
        "2024-02-30 00:00:00",
        "2024-04-31 00:00:00",
        "2024-01-31 00:00:00",
        "2024-01-01 24:00:00",
        "2024-01-01 24:00:01",
        "2024-01-01 24:10:00",
        "2024-13-01 00:00:00",
        "2024-00-01 00:00:00",
        "2024-01-32 00:00:00",
        "2024-01-00 00:00:00",
        "2024-01-01 00:00:60",
        "0000-01-01 00:00:00",
        "-0001-01-01 00:00:00",
        "-2024-01-01 00:00:00",
        "+2024-01-01 00:00:00",
        "10000-01-01 00:00:00",
        "+10000-01-01 00:00:00",
        "2023-02-29 00:00:00",
        "1900-02-29 00:00:00",
        "2000-02-29 00:00:00",
        "2024-2-3 4:5:6",
        "2024-01-01 00:00:00.5",
        "2024-01-01T00:00:00",
        " 2024-01-01 00:00:00",
        "2024-01-01 00:00:00 ",
        "2024-01-01 00:59:59",
        "2024-01-01 23:59:59",
        "2024-01-01",
        "2024-01-01 ",
        "abc",
        "",
        "2024-01-01 00:00:0",
        "2024-01-01 00:00:000",
        "2024-01-01 00:0:00",
        "2024-01-01 0:00:00",
        "2024-0-01 00:00:00",
        "202-01-01 00:00:00",
        "20240101000000",
        "99999-01-01 00:00:00",
        "9999999999-01-01 00:00:00",
        "99999999999-01-01 00:00:00",
        "1000000000-01-01 00:00:00",
    ],
    "yyyy-MM-dd": [
        "2024-05-01",
        "2024-02-30",
        "2024-1-1",
        "2024-13-01",
        "2024-01-01T00:00:00",
        "2024-01-01 ",
        "10000-01-01",
        "+10000-01-01",
        "0000-01-01",
        "0001-01-01",
        "9999-12-31",
        "1000-01-01",
        "999-01-01",
    ],
    "yyyyMMddHHmmss": [
        "20240501103000",
        "202405011030",
        "20241301103000",
        "20240230103000",
        "20240501240000",
        "20240501103060",
    ],
    "yyMMdd": ["240501", "000101", "990101", "2405"],
    "yyyyM_d": ["20245_1", "20245_31", "202412_1", "202413_1"],
    "yyyy": ["2024", "0000", "0001", "10000", "+10000", "99999", "20245", "9999999999", "99999999999", "-1"],
    "MM": ["05", "13", "00", "5", "55"],
    "HH": ["10", "24", "25", "5"],
    "HH:mm": ["10:30", "24:00", "24:01", "25:00"],
    "ss": ["30", "60", "5"],
    "HH:mm:ss": ["10:30:00", "24:00:00", "10:30:60", "10:30"],
    "yyyy-MM-dd'T'HH:mm:ss.SSS": [
        "2024-05-01T10:30:00.123",
        "2024-05-01T10:30:00.12",
        "2024-05-01T10:30:00.1234",
        "2024-05-01T10:30:00",
        "2024-05-01T10:30:00.",
    ],
    "yyyy-MM-dd[ HH:mm:ss]": [
        "2024-05-01 10:30:00",
        "2024-05-01 10:30",
        "2024-05-01",
        "2024-05-01 10",
        "2024-05-01 ",
    ],
    "yyyy-MM-dd [HH:mm[:ss]]": [
        "2024-05-01 10:30:00",
        "2024-05-01 10:30",
        "2024-05-01 10",
        "2024-05-01 ",
        "2024-05-01",
    ],
    "yyyy年MM月dd日 HH时mm分ss秒": ["2024年05月01日 10时30分00秒", "2024年5月1日 10时30分00秒"],
    "yyyy''MM''dd": ["2024'05'01", "20240501"],
    "'x'yyyy": ["x2024", "2024", "x20245"],
    "yyyy-MM-dd HH:mm:ss.SSSSSS": [
        "2024-05-01 10:30:00.123456",
        "2024-05-01 10:30:00.12345",
        "2024-05-01 10:30:00.1234567",
    ],
}


def test_iso_local_date_time_texts_match_the_jdk():
    cases = [(ISO, text) for text in iso_texts()]
    expected = java(cases)
    wrong = [
        (text, theirs, mine)
        for (_, text), theirs in zip(cases, expected)
        if not same(theirs, mine := ours(ISO, text))
    ]
    for text, theirs, mine in wrong[:40]:
        print(f"{text!r}\n  java: {theirs}\n  ours: {mine}")
    assert not wrong, f"{len(wrong)} of {len(cases)} texts differ"


@pytest.mark.parametrize("pattern", sorted(PATTERN_CASES))
def test_pattern_texts_match_the_jdk(pattern):
    cases = [(pattern, text) for text in PATTERN_CASES[pattern]]
    expected = java(cases)
    wrong = [
        (text, theirs, mine)
        for (_, text), theirs in zip(cases, expected)
        if not same(theirs, mine := ours(pattern, text))
    ]
    for text, theirs, mine in wrong[:40]:
        print(f"{pattern} {text!r}\n  java: {theirs}\n  ours: {mine}")
    assert not wrong, f"{len(wrong)} of {len(cases)} texts differ"
