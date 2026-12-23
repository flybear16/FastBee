"""Hutool's Convert, compared with the jar the Java backend loads first (hutool-all 5.8.20).

ExcelUtil and the services read cell values and request text through Convert.toStr, toInt, toLong,
toDouble, toFloat, toBigDecimal, toBool, toLongArray and toStrArray.  The oracle runs those getters
on the local JDK 8 in the backend's locale; both sides are fed the same values.
"""

import base64
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from fastbee.app.common.utils import convert
from fastbee.web.convert import float32
from fastbee.web.errors import JavaError
from fastbee.web.jackson import java_float
from fastbee.web.jdtoa import java_double

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
NO_DEFAULT = object()

TEXTS = [
    "",
    " ",
    "\t",
    "\n",
    "\u00a0",
    "\u3000",
    "\ufeff",
    "\u202a",
    "\u3164",
    "\u2800",
    "\u180e",
    "\x1c",
    "\x00",
    "0",
    "1",
    "-1",
    "+1",
    "007",
    "01",
    "1_000",
    "1 000",
    "1\t2",
    "a",
    "1a",
    "a1",
    "1.0",
    "1.5",
    ".5",
    "5.",
    "1.",
    "-",
    "+",
    "--1",
    "+-1",
    "-+1",
    "- 1",
    "+ 1",
    "1-",
    "1+",
    "1e3",
    "1E3",
    "1E+3",
    "1E-3",
    "1e+3",
    "1e-5",
    "1.5E2",
    "1E",
    "1E 3",
    "1E3.5",
    "1e400",
    "4.9e-324",
    "1E19",
    "1E18",
    "1E20",
    "0E5",
    "0E-3",
    "0.0",
    "-0",
    "-0.0",
    "0x10",
    "0X10",
    "0x",
    "0xg",
    "0x1.8p1",
    "0x0p0",
    "0x8000000000000000",
    "#5",
    "#",
    "NaN",
    "Infinity",
    "-Infinity",
    "inf",
    "\u221e",
    "-\u221e",
    "+\u221e",
    "\ufffd",
    "\ufffd1",
    "\u975e\u6570\u5b57",
    "1;2",
    "1,234",
    "1,2.5",
    "12,34,567",
    ",1",
    "1,",
    ",,",
    "1,,2",
    "1..2",
    "1.2.3",
    "1,",
    "1,234.",
    ".1,2",
    "5%",
    "5\u2030",
    "\uff11\uff12",
    "\uff11.\uff15",
    "\u0663",
    "\u0663.\u0665",
    "\u0661\u0662\u0663",
    "\u00b9\u00b2\u00b3",
    "\u00bd",
    "\u4e00",
    "\u5341",
    "2147483647",
    "2147483648",
    "-2147483648",
    "-2147483649",
    "9223372036854775807",
    "9223372036854775808",
    "-9223372036854775808",
    "-9223372036854775809",
    "18446744073709551616",
    "123456789012345678901234567890",
    "1.7976931348623157e308",
    "0.1",
    "100",
    "1.999999999999999999999",
    "0.0000001",
    "0.00000001",
    "1.0000000000000000000000001",
    "1L",
    "1l",
    "1D",
    "1d",
    "1F",
    "1f",
    "1.5d",
    "1.5f",
    "1.5L",
    " 1L ",
    "1LL",
    "12x",
    "D",
    "L",
    "F",
    "x1",
    "E5",
    "1E5%",
    "true",
    "TRUE",
    "yes",
    "y",
    "t",
    "ok",
    "on",
    "1",
    "\u662f",
    "\u5bf9",
    "\u771f",
    "\u5c0d",
    "\u221a",
    "false",
    "no",
    "2",
    "1.0",
    "null",
]
# NumberFormat reads it; the getters would then build a number of a billion digits, in Java as here
FORMAT_ONLY = [
    "1E9999999999",
    "1E4294967296",
    "1E-4294967296",
    "0E4294967296",
    "1E2147483647",
    "1E2147483648",
    "1E-2147483649",
]
NUMBERS = [
    ("int", "0"),
    ("int", "1"),
    ("int", "-1"),
    ("int", "2147483647"),
    ("int", "-2147483648"),
    ("long", "1"),
    ("long", "-1"),
    ("long", "2147483648"),
    ("long", "9223372036854775807"),
    ("long", "-9223372036854775808"),
    ("dec", "0"),
    ("dec", "1"),
    ("dec", "1.5"),
    ("dec", "1e3"),
    ("dec", "0.00"),
    ("dec", "-0.0001"),
    ("dec", "1E-7"),
    ("dec", "123456789012345678901234567890.5"),
    ("dec", "-1"),
    ("dec", "0E+5"),
    ("dec", "1E+400"),
    ("dec", "9.223372036854775808E18"),
    ("dbl", "0.0"),
    ("dbl", "0.5"),
    ("dbl", "1e-9"),
    ("dbl", "NaN"),
    ("dbl", "Infinity"),
    ("dbl", "-Infinity"),
    ("dbl", "1e400"),
    ("dbl", "3.0E20"),
    ("dbl", "1.0"),
    ("dbl", "-0.0"),
    ("dbl", "1e19"),
    ("dbl", "1.5e38"),
    ("dbl", "3.4e38"),
    ("dbl", "1e-46"),
    ("bool", "true"),
    ("bool", "false"),
    ("null", "-"),
]
OPS = ("Str", "Int", "Long", "Dbl", "Flt", "Dec", "Bool")
GETTER = {
    "Str": convert.to_str,
    "Int": convert.to_int,
    "Long": convert.to_long,
    "Dbl": convert.to_double,
    "Flt": convert.to_float,
    "Dec": convert.to_bigDecimal,
    "Bool": convert.to_bool,
    "Longs": convert.to_long_array,
    "Strs": convert.to_str_array,
}
DEFAULTS = {
    "Str": ("str", "-"),
    "Int": ("int", "7"),
    "Long": ("long", "7"),
    "Dbl": ("dbl", "7.5"),
    "Flt": ("flt", "7.5"),
    "Dec": ("dec", "7.5"),
    "Bool": ("bool", "true"),
}

pytestmark = pytest.mark.skipif(
    not LIB.exists(), reason="the Java backend's extracted jars are not in .run/bootjar"
)


@pytest.fixture(scope="session")
def classpath():
    target = ORACLE / "HutoolConvertOracle.class"
    libs = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar")))
    if not target.exists() or target.stat().st_mtime < (ORACLE / "HutoolConvertOracle.java").stat().st_mtime:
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
                str(ORACLE / "HutoolConvertOracle.java"),
            ],
            check=True,
        )
    return str(ORACLE) + ":" + libs  # the directory first: its classes are the oracle's


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode() or "-"


def value(kind: str, payload: str):
    return {
        "null": lambda: None,
        "str": lambda: payload,
        "int": lambda: int(payload),
        "long": lambda: int(payload),
        "dec": lambda: Decimal(payload),
        "dbl": lambda: float(payload),
        "flt": lambda: float32(float(payload)),
        "bool": lambda: payload == "true",
    }[kind]()


def show(op: str, result) -> str:
    if result is None:
        return "null"
    if op == "Longs":
        return "[Long[] " + ", ".join("null" if item is None else str(item) for item in result) + "]"
    if op == "Strs":
        return (
            "[String[] " + ", ".join(item.replace("\n", "\\n").replace("\r", "\\r") for item in result) + "]"
        )
    if op == "Num":
        if isinstance(result, int):
            return f"Long {result}"
        return f"Double {java_double(result)}" if isinstance(result, float) else f"BigDecimal {result}"
    if op == "Str":
        result = result.replace("\n", "\\n").replace("\r", "\\r")
    return {
        "Str": lambda: f"String {result}",
        "Int": lambda: f"Integer {result}",
        "Long": lambda: f"Long {result}",
        "Dbl": lambda: f"Double {java_double(result)}",
        "Flt": lambda: f"Float {java_float(result)}",
        "Dec": lambda: f"BigDecimal {result}",
        "Bool": lambda: f"Boolean {'true' if result else 'false'}",
    }[op]()


def mine(op: str, kind: str, payload: str, fallback) -> str:
    try:
        if fallback is NO_DEFAULT:
            result = (
                convert._parse_number(value(kind, payload))
                if op == "Num"
                else GETTER[op](value(kind, payload))
            )
        else:
            result = GETTER[op](value(kind, payload), value(*fallback))
    except JavaError as error:
        return f"EX {error.java_class}: {error.message}".replace("\n", "\\n").replace("\r", "\\r")
    return "OK " + show(op, result)


def compare(classpath, cases: list[tuple[str, str, str, object]]) -> list[tuple]:
    lines = []
    for op, kind, payload, fallback in cases:
        fields = [op, kind, payload if kind != "str" else b64(payload)]
        if fallback is not NO_DEFAULT:
            fields += [fallback[0], fallback[1] if fallback[0] != "str" else b64(fallback[1])]
        lines.append(" ".join(fields))
    run = subprocess.run(
        [
            str(JDK / "java"),
            "-Duser.language=zh",
            "-Duser.country=CN",
            "-cp",
            classpath,
            "HutoolConvertOracle",
        ],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    expected = run.stdout.rstrip("\n").split("\n")  # not splitlines: a case may hold U+001C or U+0085
    assert len(expected) == len(cases), run.stderr[-500:]
    return [
        case + (got, want)
        for case, got, want in zip(cases, [mine(*case) for case in cases], expected)
        if got != want
    ]


def test_text_through_every_getter(classpath):
    assert not compare(classpath, [(op, "str", text, NO_DEFAULT) for text in TEXTS for op in OPS])


def test_the_number_format_behind_the_numbers(classpath):
    assert not compare(classpath, [("Num", "str", text, NO_DEFAULT) for text in TEXTS + FORMAT_ONLY])


def test_numbers_booleans_and_null_through_every_getter(classpath):
    assert not compare(
        classpath, [(op, kind, payload, NO_DEFAULT) for kind, payload in NUMBERS for op in OPS]
    )


def test_a_default_is_answered_where_the_converter_throws(classpath):
    assert not compare(classpath, [(op, "str", text, DEFAULTS[op]) for text in TEXTS for op in OPS])


def test_arrays_split_on_commas(classpath):
    assert not compare(classpath, [("Longs", "str", text, NO_DEFAULT) for text in TEXTS])
    assert not compare(classpath, [("Strs", "str", text, NO_DEFAULT) for text in TEXTS])
    assert not compare(
        classpath,
        [
            ("Longs", "int", "5", NO_DEFAULT),
            ("Longs", "null", "-", NO_DEFAULT),
            ("Strs", "dec", "1.50", NO_DEFAULT),
        ],
    )
