"""Connector/J 8.0.33 reading a MySQL column, the way MyBatis's type handlers call it.

Every value a statement returns passes through ResultSet.getXxx(column), where xxx follows the
Java property's type: a String property of an int column gets "1", a Long property of a varchar
column is parsed, a Date property reads a DATETIME column.  The rules below were read off the
driver itself with tests/oracle/JdbcTypesOracle.java; tests/test_jdbc_types_oracle.py compares
this module with its output line by line, and where the output left the rule unclear the driver's
bytecode was read (BooleanValueFactory).

pymysql hands a value over as int, Decimal, float, str, bytes, datetime, date, timedelta or
None; the column's type code and scale (``Column``) tell a FLOAT from a DOUBLE and how many
fraction digits a DATETIME or TIME column keeps.  A conversion the driver refuses raises
``JdbcError`` with its SQLState: 22018 for a value of the wrong kind, 22003 for one out of
range, S1009 for a time that makes no date; a number it cannot parse raises the driver's
NumberFormatException (not an SQLException), as "NumberFormatException".

Not modelled: the suffix forms Double.parseDouble accepts ("5d").
"""

from __future__ import annotations

import datetime as dt
import importlib
import re
from decimal import Decimal
from typing import Any, NamedTuple

from fastbee.web.jackson import JFloat
from fastbee.web.jdtoa import java_double, java_float

TINY, SHORT, LONG, FLOAT, DOUBLE, TIMESTAMP, LONGLONG, INT24, DATE, TIME, DATETIME, YEAR, NEWDATE = (
    1,
    2,
    3,
    4,
    5,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
)
BIT, VARCHAR, VAR_STRING, STRING, NEWDECIMAL, BLOB = 16, 15, 253, 254, 246, 252
INT_CODES = frozenset((TINY, SHORT, LONG, LONGLONG, INT24, YEAR))


class Column(NamedTuple):
    """What the result set says of one column: pymysql's type code, and its fraction digits."""

    code: int
    scale: int = 0
    size: int = 0  # TINYINT(1) is 1


ANY = Column(0)


class JdbcError(Exception):
    """A SQLException from a getter; ``state`` is its SQLState."""

    def __init__(self, state: str):
        super().__init__(state)
        self.state = state


# ---------------------------------------------------------------- which getter a Java type uses

GETTERS = {
    "String": "getString",
    "int": "getInt",
    "Integer": "getInt",
    "short": "getShort",
    "Short": "getShort",
    "byte": "getByte",
    "Byte": "getByte",
    "long": "getLong",
    "Long": "getLong",
    "float": "getFloat",
    "Float": "getFloat",
    "double": "getDouble",
    "Double": "getDouble",
    "boolean": "getBoolean",
    "Boolean": "getBoolean",
    "BigDecimal": "getBigDecimal",
    "BigInteger": "getBigDecimal",
    "Date": "getTimestamp",
    "Timestamp": "getTimestamp",
    "java.sql.Date": "getDate",
    "java.sql.Time": "getTime",
    "java.sql.Timestamp": "getTimestamp",
    "LocalDateTime": "getObjectLocalDateTime",
    "LocalDate": "getDate",
    "LocalTime": "getTime",
    "byte[]": "getBytes",
    "Object": "getObject",
}


def getter_of(java_type: str) -> str | None:
    """The ResultSet getter MyBatis's handler for this Java type calls; None for a type that has
    no handler (a bean, a collection, an array of them)."""
    simple = java_type.strip().rpartition(".")[2]
    if simple.endswith("[]") and simple != "byte[]":
        return None
    if simple == "String":
        return "getString"
    if simple == "Object":
        return "getObject"
    for name, getter in GETTERS.items():
        if simple == name or java_type.strip() == name:
            return getter
    return None


# ---------------------------------------------------------------- reading

_WORD_TRUE = ("y", "yes", "t", "true")
_WORD_FALSE = ("n", "no", "f", "false")
_FRACTION = re.compile(r"-?\d*\.\d*")
_INTEGER = re.compile(r"-?\d+")
_NUMBER = re.compile(r"[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?[dDfF]?\Z")
INT_MIN, INT_MAX, LONG_MIN, LONG_MAX = -(2**31), 2**31 - 1, -(2**63), 2**63 - 1
FLOAT_MAX = 3.4028234663852886e38


def read(value: Any, getter: str, column: Column = ANY) -> Any:
    """ResultSet.<getter>(column) on a non-null value: the Python stand-in of the Java value
    (an int for every integer type, float for double and float, Decimal, str, bytes, datetime
    for Timestamp and LocalDateTime, date for java.sql.Date, bool)."""
    kind, raw = _kind(value, column)
    if getter == "getString":
        return _text(kind, raw, column)
    if getter == "getBytes":
        return bytes(value) if kind in ("binary", "bit") else _wire(kind, raw, column).encode()
    if getter in ("getInt", "getLong", "getShort", "getByte"):
        low, high = {
            "getInt": (INT_MIN, INT_MAX),
            "getShort": (-(2**15), 2**15 - 1),
            "getByte": (-128, 127),
            "getLong": (LONG_MIN, LONG_MAX),
        }[getter]
        number = _whole(kind, raw)
        if number < low or number > high:
            raise JdbcError("22003")
        return number
    if getter == "getDouble":
        return _real(kind, raw)
    if getter == "getFloat":
        number = _real(kind, raw)
        if number != number or abs(number) > FLOAT_MAX:
            raise JdbcError("22003")
        return JFloat(number)
    if getter == "getBoolean":
        return _boolean(kind, raw)
    if getter == "getBigDecimal":
        return _decimal(kind, raw)
    if getter == "getDate" and kind == "time":
        return dt.date(
            1970, 1, 1
        )  # a time of day on the epoch day, whatever the time: getDate keeps the day alone
    if getter == "getTime":
        moment = _moment(kind, raw)
        return dt.time(moment.hour, moment.minute, moment.second, moment.microsecond)
    if getter in ("getTimestamp", "getDate", "getObjectLocalDateTime"):
        moment = _moment(kind, raw)
        return dt.date(moment.year, moment.month, moment.day) if getter == "getDate" else moment
    if getter == "getObject":
        return _object(kind, raw, column, value)
    raise ValueError(f"no such getter: {getter}")


def _kind(value: Any, column: Column) -> tuple[str, Any]:
    """(the sort of column the value came from, the value as this module reads it)."""
    if isinstance(value, bool):
        return "int", int(value)
    if isinstance(value, int):
        return "int", value
    if isinstance(value, Decimal):
        return "decimal", value
    if isinstance(value, float):
        return ("float", value) if column.code == FLOAT else ("double", value)
    if isinstance(value, str):
        return "text", value
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        if column.code == BIT:
            return "bit", int.from_bytes(raw, "big")
        return "binary", raw
    if isinstance(value, dt.datetime):
        return "datetime", value
    if isinstance(value, dt.date):
        return "date", value
    if isinstance(value, dt.timedelta):
        return "time", value
    raise TypeError(f"a column value of {type(value).__name__}")


def _digits(moment: Any) -> str:
    return f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}"


def _text(kind: str, raw: Any, column: Column) -> str:
    """getString."""
    if kind in ("int", "bit"):
        return str(raw)
    if kind == "decimal":
        return str(raw)
    if kind == "float":
        return java_float(raw)
    if kind == "double":
        return java_double(raw)
    if kind == "text":
        return raw
    if kind == "binary":
        return raw.decode("utf-8", "replace")  # each byte that is not UTF-8 becomes U+FFFD
    if kind == "date":
        return _digits(raw)
    if kind == "datetime":
        return f"{_digits(raw)} {raw.hour:02d}:{raw.minute:02d}:{raw.second:02d}" + _fraction(
            raw.microsecond, column.scale
        )
    if kind == "binary" and not raw:
        return ""  # an empty binary reads like an empty string
    seconds = raw.days * 86400 + raw.seconds
    micro = raw.microseconds
    hours, rest = divmod(abs(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    text = f"-{hours}:{minutes:02d}:{secs:02d}" if seconds < 0 else f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return text + _fraction(micro, column.scale)


def _fraction(micro: int, scale: int, wire: bool = False) -> str:
    """The fraction digits: the server's own text keeps the column's scale even for a zero
    fraction (wire); getString drops a zero fraction."""
    if not scale or not micro and not wire:
        return ""
    digits = micro * 10 ** (scale - 6) if scale >= 6 else micro // 10 ** (6 - scale)
    return f".{digits:0{scale}d}"


def _wire(kind: str, raw: Any, column: Column) -> str:
    """getBytes: the bytes the server sent, which for a FLOAT or DOUBLE column are the server's
    own text of the number (lower-case e, no e+), not getString's."""
    if kind == "bit":
        return str(raw)
    if kind in ("float", "double"):
        return str(int(raw)) if raw == int(raw) and abs(raw) < 1e15 else repr(raw).replace("e+", "e")
    if kind == "datetime":
        return f"{_digits(raw)} {raw.hour:02d}:{raw.minute:02d}:{raw.second:02d}" + _fraction(
            raw.microsecond, column.scale, wire=True
        )
    if kind == "time":
        seconds = raw.days * 86400 + raw.seconds
        sign = "-" if seconds < 0 else ""
        hours, rest = divmod(abs(seconds), 3600)
        return f"{sign}{hours:02d}:{rest // 60:02d}:{rest % 60:02d}" + _fraction(
            raw.microseconds, column.scale, wire=True
        )
    return _text(kind, raw, column)


def _number_text(text: str) -> float | None:
    """The string column's value on the number paths of the driver: None where the text is no
    number at all (SQLException 22018), a float otherwise or JdbcError for text shaped like a
    number it cannot parse (NumberFormatException: "true" holds an e)."""
    if text == "":
        return 0.0
    if "e" in text or "E" in text or _FRACTION.fullmatch(text):
        match = _NUMBER.fullmatch(text)
        if match is None:
            raise JdbcError("NumberFormatException")
        return float(text.rstrip("dDfF"))
    if _INTEGER.fullmatch(text):
        return float(text)
    return None


def _whole(kind: str, raw: Any) -> int:
    """getInt, getLong and their narrower brothers: a whole number toward zero."""
    if kind in ("int", "bit"):
        return raw
    if kind in ("decimal", "float", "double"):
        number = float(raw)
        if number != number or number in (float("inf"), float("-inf")):
            raise JdbcError("22003")
        return int(number)
    if kind == "binary" and not raw:
        kind, raw = "text", ""
    if kind == "text":
        number = _number_text(raw)
        if number is None:
            raise JdbcError("22018")
        return int(number)
    raise JdbcError("22018")


def _real(kind: str, raw: Any) -> float:
    if kind in ("int", "bit"):
        return float(raw)
    if kind == "decimal":
        return float(raw)
    if kind in ("float", "double"):
        return raw
    if kind == "binary" and not raw:
        kind, raw = "text", ""
    if kind == "text":
        number = _number_text(raw)
        if number is None:
            raise JdbcError("22018")
        return number
    raise JdbcError("22018")


def _boolean(kind: str, raw: Any) -> bool:
    """getBoolean: the driver's own rule, true for -1 and for every positive number."""
    if kind in ("int", "bit"):
        return raw == -1 or raw > 0
    if kind == "decimal":
        return raw == -1 or raw > 0
    if kind in ("float", "double"):
        return raw == -1.0 or raw > 0
    if kind == "binary" and not raw:
        kind, raw = "text", ""
    if kind == "text":
        if raw == "":
            return False
        lowered = raw.lower()
        if lowered in _WORD_TRUE:
            return True
        if lowered in _WORD_FALSE:
            return False
        if "e" in raw or "E" in raw or _FRACTION.fullmatch(raw):
            number = _number_text(raw)
            return number == -1.0 or number > 0
        if _INTEGER.fullmatch(raw):
            return raw == "-1" or not raw.startswith("-") and int(raw) > 0
        raise JdbcError("22018")
    raise JdbcError("22018")


def _decimal(kind: str, raw: Any) -> Decimal:
    """getBigDecimal."""
    if kind in ("int", "bit"):
        return Decimal(raw)
    if kind == "decimal":
        return raw
    if kind == "float":
        return Decimal(java_float(raw))
    if kind == "double":
        return Decimal(java_double(raw))
    if kind == "binary" and not raw:
        kind, raw = "text", ""
    if kind == "text":
        if raw == "":
            return Decimal(0)
        number = _number_text(raw)
        if number is None:
            raise JdbcError("22018")
        if "e" in raw or "E" in raw or _FRACTION.fullmatch(raw):
            return Decimal(java_double(number))
        return Decimal(raw)
    raise JdbcError("22018")


def _moment(kind: str, raw: Any) -> dt.datetime:
    """getTimestamp, getDate, getTime and getObject(LocalDateTime.class): a date at midnight, a
    time on 1970-01-01 when it is a time of day."""
    if kind == "datetime":
        return raw
    if kind == "date":
        return dt.datetime(raw.year, raw.month, raw.day)
    if kind == "time":
        seconds = raw.days * 86400 + raw.seconds + raw.microseconds / 1_000_000
        if not 0 <= seconds < 86400:
            raise JdbcError("S1009")
        return dt.datetime(1970, 1, 1) + dt.timedelta(seconds=seconds)
    raise JdbcError("22018")


class LocalDateTime(dt.datetime):
    """A java.time.LocalDateTime, the getObject() of a DATETIME column: Jackson prints it without an offset."""

    def __new__(cls, moment: dt.datetime):
        return super().__new__(
            cls,
            moment.year,
            moment.month,
            moment.day,
            moment.hour,
            moment.minute,
            moment.second,
            moment.microsecond,
        )


class SqlTime(dt.time):
    """A java.sql.Time, the getObject() of a TIME column."""


def _object(kind: str, raw: Any, column: Column, value: Any) -> Any:
    """getObject: the driver's own classes for the column (Integer, Long or BigInteger, Boolean,
    BigDecimal, Float, Double, String, byte[], LocalDateTime, Timestamp, Date, Time)."""
    if kind == "bit":
        return (raw == -1 or raw > 0) if column.size == 1 else bytes(value)
    if kind == "int":
        return raw == -1 or raw > 0 if column.code == TINY and column.size == 1 else raw
    if kind == "float":
        return JFloat(raw)
    if kind == "datetime":
        return LocalDateTime(raw) if column.code == DATETIME else raw
    if kind == "time":
        moment = _moment(kind, raw)
        return SqlTime(moment.hour, moment.minute, moment.second, moment.microsecond)
    return raw


# what Jackson makes of the two classes above when they sit in a Map result (tests/test_jackson_sql_time_oracle.py)
jackson = importlib.import_module("fastbee.web.jackson")
jackson.prints_as(LocalDateTime, jackson.iso_local)
jackson.prints_as(SqlTime, lambda value: value.strftime("%H:%M:%S"))
