"""Every column type of the MySQL server, read with every getter, as Connector/J 8.0.33 reads it.

The oracle is tests/oracle/JdbcTypesOracle.java, run with the local JDK 8 and the driver the
backend bundles, against the oracle copy of the database (tools/dbkit.py).  It fills a temporary
table (it dies with the connection) and prints one line per cell and getter.  The same statements
are run here through the engine, and the same cells are read with fastbee.mybatis.jdbc_types.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

import pytest

from fastbee.db import engine as db_engine
from fastbee.mybatis import jdbc_types
from fastbee.web.jackson import JFloat
from fastbee.web.jdtoa import java_double, java_float

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
CONNECTOR = LIB / "mysql-connector-j-8.0.33.jar"
URL = "jdbc:mysql://localhost:3308/fastbee_oracle?useUnicode=true&characterEncoding=utf8&zeroDateTimeBehavior=convertToNull&useSSL=false&serverTimezone=GMT%2B8&allowPublicKeyRetrieval=true"
CREDENTIALS = ("root", "fastbee")  # the harness database and its local password, from tools/dbkit.py

GETTERS = (
    "getString",
    "getInt",
    "getLong",
    "getDouble",
    "getFloat",
    "getBoolean",
    "getBigDecimal",
    "getTimestamp",
    "getDate",
    "getObjectLocalDateTime",
    "getBytes",
    "getObject",
)
CLASSES = {
    jdbc_types.TINY: "java.lang.Integer",
    jdbc_types.SHORT: "java.lang.Integer",
    jdbc_types.INT24: "java.lang.Integer",
    jdbc_types.LONG: "java.lang.Integer",
}


@pytest.fixture(scope="session")
def oracle():
    if not (JDK / "java").exists() or not CONNECTOR.exists():
        pytest.skip("JDK 8 or the bundled MySQL driver is not installed")
    source = ORACLE / "JdbcTypesOracle.java"
    target = ORACLE / "JdbcTypesOracle.class"
    if not target.exists() or target.stat().st_mtime < source.stat().st_mtime:
        subprocess.run(
            [str(JDK / "javac"), "-encoding", "UTF-8", "-nowarn", "-d", str(ORACLE), str(source)], check=True
        )
    run = subprocess.run(
        [
            str(JDK / "java"),
            "-Duser.timezone=Asia/Shanghai",
            "-Dfile.encoding=UTF-8",
            "-cp",
            str(ORACLE) + ":" + str(CONNECTOR),
            "JdbcTypesOracle",
            URL,
            *CREDENTIALS,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.splitlines()


def statements() -> list[str]:
    """The CREATE TEMPORARY TABLE and INSERT statements of the oracle, as it runs them: its string
    literals, concatenated and unescaped."""
    text = (ORACLE / "JdbcTypesOracle.java").read_text(encoding="utf-8")
    tail = literals(text, "String tail = ", ");")[0]
    create = "".join(literals(text, 'execute("CREATE TEMPORARY TABLE', 'c_blob BLOB)"'))
    inserts = []
    for body in re.findall(r"insert\(conn, (.*?)\);", text, re.DOTALL):
        statement = "".join(literals(text, "insert(conn, ", ");", within=body))
        inserts.append(
            "INSERT INTO jdbc_types_probe VALUES (" + statement + (tail if "+ tail" in body else "") + ")"
        )
    return [create, *inserts]


def literals(text: str, start: str, end: str, within: str | None = None) -> list[str]:
    """The string literals between two markers (inside ``within`` when given), unescaped."""
    scope = (
        text[text.index(start) : text.index(end, text.index(start)) + len(end)] if within is None else within
    )
    return [java_string(literal) for literal in re.findall(r'"((?:[^"\\]|\\.)*)"', scope)]


def java_string(body: str) -> str:
    return body.replace('\\"', '"').replace("\\\\", "\\")


@pytest.fixture(scope="session")
def rows():
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/dbkit.py"),
            "restore",
            "--target",
            "fastbee_engine_test",
            "--from",
            str(ROOT / "snapshots/seed.sql.gz"),
        ],
        check=True,
    )
    db_engine.configure(database="fastbee_engine_test")
    with db_engine.transaction() as connection:
        raw = (
            connection.connection.cursor()
        )  # the driver's own cursor: the statements carry MySQL literals as they are
        for statement in statements():
            raw.execute(statement)
        result = db_engine.execute("SELECT * FROM jdbc_types_probe")
    return result


def escaped(text: str) -> str:
    out = []
    for char in text:
        if char == "\\":
            out.append("\\\\")
        elif char < " " or char > "~":
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    return "".join(out)


def fraction(micro: int) -> str:
    digits = f"{micro * 1000:09d}".rstrip("0")
    return "." + digits.ljust(len(digits) + (-len(digits) % 3), "0") if micro else ""


def date_text(value: dt.date) -> str:
    return f"{value.year:04d}-{value.month:02d}-{value.day:02d}"


def local_date_time_text(value: dt.datetime) -> str:
    clock = f"{value.hour:02d}:{value.minute:02d}" + (
        f":{value.second:02d}" if value.second or value.microsecond else ""
    )
    return f"{date_text(value)}T{clock}{fraction(value.microsecond)}"


def timestamp_text(value: dt.datetime) -> str:
    return f"{date_text(value)} {value.hour:02d}:{value.minute:02d}:{value.second:02d}" + (
        ".0" if not value.microsecond else "." + f"{value.microsecond * 1000:09d}".rstrip("0")
    )


def text(value, getter: str, column: jdbc_types.Column) -> str | tuple[str, ...]:
    """The text the oracle prints for a Java value, computed from the Python stand-in; a tuple
    where the driver's class depends on something the description does not tell."""
    if getter == "getObject":
        kind = type(value).__name__
        if isinstance(value, jdbc_types.LocalDateTime):
            return "OK:java.time.LocalDateTime:" + local_date_time_text(value)
        if isinstance(value, jdbc_types.SqlTime):
            clock = f"{value.hour:02d}:{value.minute:02d}" + (
                f":{value.second:02d}" if value.second or value.microsecond else ""
            )
            return "OK:Time:" + clock + fraction(value.microsecond)
        if isinstance(value, dt.datetime):
            return "OK:Timestamp:" + timestamp_text(value)
        if isinstance(value, dt.date):
            return "OK:Date:" + date_text(value)
        if isinstance(value, bool):
            return "OK:java.lang.Boolean:" + str(value).lower()
        if isinstance(value, bytes):
            return "OK:[B:" + value.hex()
        if isinstance(value, JFloat):
            return "OK:java.lang.Float:" + java_float(value)
        if isinstance(value, float):
            return "OK:java.lang.Double:" + java_double(value)
        if isinstance(value, int):
            # BIGINT: signed is a Long and unsigned a BigInteger, and the driver's description does not say which
            heads = (
                ("java.lang.Long", "java.math.BigInteger")
                if column.code == jdbc_types.LONGLONG
                else (CLASSES[column.code],)
            )
            return tuple("OK:" + head + ":" + str(value) for head in heads)
        return (
            "OK:"
            + {"int": "java.lang.Integer", "Decimal": "java.math.BigDecimal", "str": "java.lang.String"}[kind]
            + ":"
            + escaped(str(value))
        )
    if getter == "getBytes":
        return "OK:" + value.hex()
    if isinstance(value, JFloat):
        return "OK:" + java_float(value)
    if isinstance(value, float):
        return "OK:" + java_double(value)
    if isinstance(value, bool):
        return "OK:" + str(value).lower()
    if isinstance(value, dt.datetime):
        return "OK:" + local_date_time_text(value)
    if isinstance(value, dt.date):
        return "OK:" + date_text(value)
    return "OK:" + escaped(str(value))


def test_every_cell_and_getter_matches_the_driver(oracle, rows):
    columns = {
        label: jdbc_types.Column(code, scale, size) for label, (code, scale, size) in rows.columns.items()
    }
    mine = {}
    for index, row in enumerate(rows.rows, 1):
        for label, value in row.items():
            for getter in GETTERS:
                if value is None:
                    continue
                try:
                    got = text(jdbc_types.read(value, getter, columns[label]), getter, columns[label])
                except jdbc_types.JdbcError as error:
                    got = f"ERR:{error.state}"
                mine[(index, label, getter)] = (got,) if isinstance(got, str) else got
    theirs = {}
    for line in oracle:
        row, label, _type, getter, rest = line.split("|", 4)
        if row != "8":  # a null cell never reaches the getter in MyBatis
            theirs[(int(row), label, getter)] = rest
    assert set(theirs) == set(mine)
    mismatched = [(key, rest, mine[key]) for key, rest in theirs.items() if rest not in mine[key]]
    assert mismatched == []


def test_the_java_types_and_their_getters():
    assert (
        jdbc_types.getter_of("String") == "getString" and jdbc_types.getter_of("java.lang.Long") == "getLong"
    )
    assert jdbc_types.getter_of("int") == "getInt" and jdbc_types.getter_of("boolean") == "getBoolean"
    assert (
        jdbc_types.getter_of("BigDecimal") == "getBigDecimal"
        and jdbc_types.getter_of("Date") == "getTimestamp"
    )
    assert (
        jdbc_types.getter_of("LocalDateTime") == "getObjectLocalDateTime"
        and jdbc_types.getter_of("byte[]") == "getBytes"
    )
    for unsupported in (
        "List<SysRole>",
        "SysDept",
        "Long[]",
        "Object[]",
        "Map<String,Object>",
        "T",
        "JSONObject",
    ):
        assert jdbc_types.getter_of(unsupported) is None


def test_an_int_column_into_a_string_property_reads_as_text():
    assert jdbc_types.read(1, "getString") == "1" and jdbc_types.read(-128, "getString") == "-128"
    assert jdbc_types.read(b"\xaa", "getString", jdbc_types.Column(jdbc_types.BIT)) == "170"
    assert jdbc_types.read(1, "getBoolean") is True and jdbc_types.read(0, "getBoolean") is False
    assert (
        jdbc_types.read(-1, "getBoolean") is True and jdbc_types.read(-2, "getBoolean") is False
    )  # the driver's own rule
    assert jdbc_types.read("12.50", "getInt") == 12 and jdbc_types.read("", "getInt") == 0
    with pytest.raises(jdbc_types.JdbcError, match="22003"):
        jdbc_types.read(2**31, "getInt")
    with pytest.raises(jdbc_types.JdbcError, match="22018"):
        jdbc_types.read("abc", "getLong")
    with pytest.raises(jdbc_types.JdbcError, match="NumberFormatException"):
        jdbc_types.read("true", "getLong")
