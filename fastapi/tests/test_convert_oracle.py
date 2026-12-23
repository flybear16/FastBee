"""Request text becomes Java values through Spring 5.3.39 and FastBee's own DateUtils.

The oracle runs those jars on the local JDK 8: CustomNumberEditor for each number type,
StringToBooleanConverter, DateUtils.parseDate.  Both sides are fed the same strings.
"""

import base64
import struct
import subprocess
from pathlib import Path

import pytest

from fastbee.web import convert
from fastbee.web.convert import ConversionError
from fastbee.web.jackson import java_double
from fastbee.web.text import java_str

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
COMMON = ROOT.parent / "springboot/fastbee-common/target/classes"
TYPES = ("Long", "Integer", "BigDecimal", "Double", "Byte", "Short", "Float")

NUMBERS = [
    "",
    " ",
    "\t\n",
    "0",
    "1",
    "-1",
    "+1",
    "+5",
    "01",
    "007",
    "010",
    "1_000",
    "1 000",
    "1\t2",
    "a",
    "1a",
    "1.0",
    "1e3",
    "-0",
    "--1",
    "+-1",
    "-",
    "+",
    "127",
    "128",
    "-128",
    "-129",
    "255",
    "256",
    "32767",
    "32768",
    "-32769",
    "2147483647",
    "2147483648",
    "-2147483648",
    "-2147483649",
    "9223372036854775807",
    "9223372036854775808",
    "-9223372036854775808",
    "-9223372036854775809",
    "0x1f",
    "0X1F",
    "#5",
    "-#5",
    "-0x1f",
    "+0x1f",
    "0x",
    "0xg",
    "#",
    "-0x",
    "0x8000000000000000",
    "-0x8000000000000000",
    "0xffffffffffffffff",
    "0x7fffffffffffffff",
    "0x80000000",
    "-0x80000000",
    "0xffffffff",
    "0x100000000",
    "0x80",
    "0x7f",
    "0x7fff",
    "0x8000",
    "0x-1",
    "-0x-1",
    "0x+1",
    "0x 1f",
    "0b101",
    "o17",
    "1E3",
    "1e3",
    "12.5",
    ".5",
    "5.",
    "1.",
    ".",
    "e5",
    "1e5",
    "1e+5",
    "1e-5",
    "1d",
    "1D",
    "1f",
    "1.5d",
    "0x1p3",
    "NaN",
    "nan",
    "Infinity",
    "-Infinity",
    "inf",
    "1e400",
    "1e-400",
    "4.9e-324",
    "1.7976931348623157e308",
    "0.1",
    "100",
    "1E+3",
    "0.000",
    "-0.0",
    "0.0",
    "12.50",
    "1.2.3",
    "1..2",
    "1e5.5",
    "++1",
    "１",
    "１２",
    "1٠",
    "٣",
    "\u00a01",
    "\u200b1",
    "\u3000１",
    "\ufeff1",
    "١",
    "9223372036854775807.0",
    "0.0000001",
    "1e-2147483648",
    "1e2147483647",
    "1e2147483648",
    "1e-2147483649",
    "123456789012345678901234567890",
    "3.14159",
    "2.5E-10",
    "7.",
    "+.5",
    "-.5",
    "1e",
    "1e+",
    "e",
    "+e",
    "0x1.8p1",
    "1__0",
    "-",
    "+1",
    "00",
    "-00",
    "99999999999999999999999999",
    "0.1e1",
    "1e01",
    " 1 ",
    "1\n",
    "\n1",
    "0e0",
]
BOOLEANS = [
    "",
    " ",
    "true",
    "TRUE",
    "True",
    "on",
    "ON",
    "yes",
    "1",
    "false",
    "off",
    "no",
    "0",
    " y ",
    "t",
    "2",
    "-1",
    "truee",
    "\ttrue\n",
    "TrUe",
    "null",
    "是",
    "01",
    "１",
]
DATES = [
    "2021-12-15",
    "2021-1-5",
    "2021-13-01",
    "2021-00-15",
    "2021-02-30",
    "2021-01-0",
    "2021-01-32",
    "2021-01-01 25:00:00",
    "2021-01-01 10:20",
    "2021-01-01 10:20:30.555",
    "2021-01-01T10:20:30",
    "2021/01/01",
    "2021.01.01",
    "2021-01",
    "2021-1",
    "20210101",
    "not a date",
    "",
    " ",
    "2021-01-01 ",
    " 2021-01-01",
    "+2021-01-01",
    "-2021-01-01",
    "2021--01-01",
    "2021-01-01 10",
    "2021-01-01 10:",
    "2021/1/1 1:2:3",
    "0001-01-01",
    "2021-12-31 23:59:60",
    "2021-02-29",
    "2100-02-29",
    "2021-04-31",
    "2021-01-01 24",
    "2021-01-01 -1:00:00",
    "2021-01-01 00:00:-1",
    "2021-06-31",
    "1-1-1",
    "2021-1-1 0:0",
    "2,021-01-01",
    "2021-01-01 10:20:30 ",
    "2021-011-01",
    "2021-111-01",
    "2021-01-01 100:20:3",
    "2021-01-01 12:345",
    "\t2021-01-01",
    "\n2021-01-01",
    "  2021-01-01",
    "2021- 01-01",
    "2021-01-01  10:20",
    "2021-01-01  21:36:18",
    "2021-123",
    "2021-01-01 123:45:00",
    "2,021-01-01",
    "２０２１-０１-０１",
    "2021-01-01x",
    "2021-01-011",
    "2021-011-01",
    "2021-01-01 123:456:789",
    "2021-12-15 21:36",
    "2021-12",
    "2021/12",
    "2021.12",
    "2021-01-01 00:00:00",
    "２０２１-12-15",
    "2021-１２-15",
]

pytestmark = pytest.mark.skipif(
    not LIB.exists() or not (COMMON / "com/fastbee/common/utils/DateUtils.class").exists(),
    reason="the built Java backend (or its extracted jars) is missing",
)


@pytest.fixture(scope="session")
def classpath():
    target = ORACLE / "ConvertOracle.class"
    libs = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar"))) + ":" + str(COMMON)
    if not target.exists() or target.stat().st_mtime < (ORACLE / "ConvertOracle.java").stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-nowarn",
                "-cp",
                libs,
                "-d",
                str(ORACLE),
                str(ORACLE / "ConvertOracle.java"),
            ],
            check=True,
        )
    return libs + ":" + str(ORACLE)


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode() or "-"  # "-" carries the empty string


def _ok(value) -> str:
    return "OK " + ("null" if value is None else str(value))


def mine(mode: str, java_type: str | None, text: str) -> str:
    try:
        if mode == "number":
            value = convert.parse_number(text, java_type)
            if value is None:
                return "OK null"
            if isinstance(value, float):
                if (
                    java_type == "Float"
                ):  # JDK 8 prints a tie case with one digit more; compare the float itself
                    return "OK float " + repr(struct.unpack("<f", struct.pack("<f", value))[0])
                return "OK " + java_double(value)
            return "OK " + str(value)
        if mode == "bool":
            return _ok(convert.to_bool(text)).replace("True", "true").replace("False", "false")
        if mode == "boolcs":
            return _ok(convert.to_bool_cs(text)).replace("True", "true").replace("False", "false")
        value = convert.parse_date(text)
        return "OK " + ("null" if value is None else f"{value.year:04d}-" + value.strftime("%m-%d %H:%M:%S"))
    except ConversionError as error:
        if mode == "boolcs":  # the conversion service wraps the converter's exception
            return (
                f"EX org.springframework.core.convert.ConversionFailedException: Failed to convert from type [java.lang.String]"
                f" to type [java.lang.Boolean] for value [{text}]; nested exception is {error.java_class}: {error.message}"
            )
        return f"EX {error.java_class}: {java_str(error.message)}"


def compare(classpath, cases: list[tuple[str, str | None, str]]) -> list[tuple]:
    lines = [" ".join([mode, java_type or "-", b64(text)]) for mode, java_type, text in cases]
    result = subprocess.run(
        [str(JDK / "java"), "-Duser.timezone=Asia/Shanghai", "-cp", classpath, "ConvertOracle"],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    expected = result.stdout.splitlines()
    # a Float result is compared as the float itself, not as the text JDK 8 prints (see java_float)
    for i, (mode, java_type, _) in enumerate(cases):
        if (
            mode == "number"
            and java_type == "Float"
            and expected[i].startswith("OK ")
            and expected[i] != "OK null"
        ):
            expected[i] = "OK float " + repr(
                struct.unpack("<f", struct.pack("<f", float(expected[i][3:].rstrip("fF"))))[0]
            )
    assert len(expected) == len(cases), result.stderr[-500:]
    out = []
    for case, got, want in zip(cases, [mine(*case) for case in cases], expected):
        if got == want:
            continue
        if case[0] == "number" and case[1] == "Double" and got.startswith("OK ") and want.startswith("OK "):
            # JDK 8 rounds a subnormal double to fewer significant digits than the shortest round trip
            if float(got[3:]) == float(want[3:]) and abs(float(got[3:])) < 2.2250738585072014e-308:
                continue
        out.append((case, got, want))
    return out


def test_numbers_match_spring(classpath):
    cases = [("number", java_type, text) for java_type in TYPES for text in NUMBERS]
    differences = compare(classpath, cases)
    assert not differences, differences[:12]


def test_booleans_match_spring(classpath):
    assert not compare(
        classpath, [("bool", None, text) for text in BOOLEANS] + [("boolcs", None, text) for text in BOOLEANS]
    )


def test_dates_match_fastbee(classpath):
    assert not compare(classpath, [("date", None, text) for text in DATES])
