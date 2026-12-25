"""JSON output that matches Jackson on the Spring Boot side, byte for byte.

Jackson's rules that are visible in responses, and how they map here:

- A bean serializes its properties superclass first, then subclass, in declaration
  order, then getter-only properties. Generated beans declare that order in
  ``__fields__``.
- ``java.util.Date`` with ``@JsonFormat`` prints the pattern. Without it Jackson prints
  ISO-8601 with a millisecond part and the JVM offset (``2026-12-20T03:36:10.000+08:00``).
  ``LocalDateTime`` prints ISO-8601 without an offset.
- Nulls are written unless the field says ``NON_NULL`` or ``NON_EMPTY``.
- ``HashMap`` and ``HashSet`` iterate in hash-bucket order, ``LinkedHashMap`` and
  ``LinkedHashSet`` in insertion order, ``TreeMap`` and ``TreeSet`` sorted. The
  container classes below carry that intent, and ``dumps`` renders each in its Java order.
  A bucket that grows to eight entries in a table of 64 or more becomes a red-black tree
  whose root comes first when iterated; ``java_hash_order`` does not model that.
- ``double`` prints through Java's ``Double.toString`` (``1.0E7``, ``0.001``, ``12.0``) and
  ``BigDecimal`` keeps its scale (``12.50``).

Ported code keeps Java names: ``AjaxResult.success()``, ``ajax.put("token", token)``,
``TableDataInfo(rows, total)``.
"""

from __future__ import annotations

import base64
import datetime as dt
import re
import struct
from collections.abc import Callable
from decimal import Decimal
from typing import Any, NamedTuple

from fastbee.web import zones
from fastbee.web.jdtoa import java_double, java_float

JAVA_MAX_INT = 2147483647
# JDBC reads DATETIME values in a fixed GMT+8 (serverTimezone=GMT%2B8 in the JDBC URL), so a
# naive datetime from the driver means that fixed offset. java.util.Date values print in the
# JVM default zone, which is a real zone with its history (China had daylight saving 1986-1991).
DB_TZ = dt.timezone(dt.timedelta(hours=8))
# The application zone as JDK 8 keeps it (fastbee/web/tztable.py): its table row, and so its
# history, from the local mean time of 1900 to the daylight saving of 1986-1991.
APP_ZONE = zones.row_of("Asia/Shanghai")
if APP_ZONE is None:
    raise RuntimeError("the tz table has no row for Asia/Shanghai")
APP_TZ = zones.Zone(APP_ZONE)  # the same zone for datetime.astimezone, now and fromtimestamp
# GregorianCalendar reads and writes dates before 1582-10-15 in the Julian calendar
CUTOVER_ORDINAL = dt.date(1582, 10, 15).toordinal()
_JDN_OF_YEAR_ONE = 1721426  # the Julian day number of 0001-01-01 in the Gregorian calendar


def ordinal(year: int, month: int, day: int = 1, julian: bool = False) -> int:
    """The day number of a calendar date, counted from 0001-01-01 of the proleptic Gregorian
    calendar; ``julian`` reads the fields as a date of the Julian calendar."""
    if not julian:
        return dt.date(year, month, day).toordinal()
    a = (14 - month) // 12
    y, m = year + 4800 - a, month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083 - _JDN_OF_YEAR_ONE + 1


def julian_fields(day_number: int) -> tuple[int, int, int]:
    """The Julian calendar date of a day number."""
    c = day_number + _JDN_OF_YEAR_ONE - 1 + 32082
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    return d - 4800 + m // 10, m + 3 - 12 * (m // 10), e - (153 * m + 2) // 5 + 1


def _at_app_tz(moment: dt.datetime) -> dt.datetime:
    """The instant in the application zone, as JDK 8 sees it.  A naive datetime is a GMT+8 wall
    clock; its offset is looked up for the UTC instant it names."""
    wall = moment if moment.tzinfo is None else moment.astimezone(DB_TZ).replace(tzinfo=None)
    try:
        offset = zones.offset_at(APP_ZONE, wall - dt.timedelta(hours=8))
    except OverflowError:  # no such instant: before the zone's first transition, on its raw offset
        offset = zones.raw_offset(APP_ZONE)
    return (wall + dt.timedelta(seconds=offset - 8 * 3600)).replace(
        tzinfo=dt.timezone(dt.timedelta(seconds=offset))
    )


def _calendar_fields(local: dt.datetime) -> tuple[int, int, int]:
    """The year, month and day a SimpleDateFormat writes for a local date: Julian before the cutover."""
    day_number = local.date().toordinal()
    if day_number < CUTOVER_ORDINAL:
        return julian_fields(day_number)
    return local.year, local.month, local.day


def java_hash(value: Any) -> int:
    """hashCode() of a HashMap key or a HashSet element, as an unsigned 32-bit int: what a String,
    a Long or Integer, a Double, a Float (a JFloat), a Boolean, a null or a BigDecimal hashes to
    in Java.  Anything else hashes by identity in Java, so no order of it can be reproduced."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return 1231 if value else 1237
    if isinstance(value, int):
        bits = value & 0xFFFFFFFFFFFFFFFF  # Long.hashCode: the two halves xor'd
        return (bits ^ (bits >> 32)) & 0xFFFFFFFF
    if isinstance(value, JFloat):
        return (
            0x7FC00000 if value != value else struct.unpack("<I", struct.pack("<f", value))[0]
        )  # Float.hashCode: the float's bits
    if isinstance(value, float):
        bits = struct.unpack("<Q", struct.pack("<d", value))[0]  # Double.hashCode: of the bit pattern
        return (bits ^ (bits >> 32)) & 0xFFFFFFFF
    if isinstance(value, str):
        h = 0
        for ch in value:
            code = ord(ch)
            units = (
                (0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF))
                if code > 0xFFFF
                else (code,)
            )
            for unit in units:  # UTF-16 code units, so a surrogate pair counts twice
                h = (h * 31 + unit) & 0xFFFFFFFF
        return h
    if isinstance(value, Decimal):  # 31 times the unscaled value's hash, plus the scale
        sign, digits, exponent = value.as_tuple()
        unscaled = int("".join(str(digit) for digit in digits) or 0) * (-1 if sign else 1)
        if not isinstance(exponent, int) or not -(2**63) <= unscaled < 2**63:
            return hash(value) & 0xFFFFFFFF  # BigInteger.hashCode: not ported
        return (31 * java_hash(unscaled) - exponent) & 0xFFFFFFFF
    return hash(value) & 0xFFFFFFFF


def java_hash_order(items: list[Any]) -> list[Any]:
    """Iteration order of a java.util.HashMap or HashSet that received these items in this order:
    by the bucket their spread hash selects, and within a bucket as they came."""
    cap = 16
    while len(items) > cap * 3 // 4:
        cap <<= 1
    position = {id(item): index for index, item in enumerate(items)}
    return sorted(
        items, key=lambda item: ((java_hash(item) ^ (java_hash(item) >> 16)) & (cap - 1), position[id(item)])
    )


def java_merge_order(items: list[Any]) -> list[Any]:
    """Iteration order of a java.util.HashMap that received these items in this order through
    merge, as Collectors.toMap feeds one on JDK 8 (the table grows at the start of the insert
    that finds more than three quarters of it, not after the one that fills it): a new entry goes
    to the head of its bucket, and a growth splits each old bucket in two keeping the chain's
    order."""

    def bucket_of(key: Any, capacity: int) -> int:
        spread = java_hash(key)
        return (spread ^ (spread >> 16)) & (capacity - 1)

    capacity, threshold, size = 16, 12, 0
    table: list[list[Any]] = [[] for _ in range(capacity)]
    for key in items:
        if any(existing == key for existing in table[bucket_of(key, capacity)]):
            continue  # merge over an existing key: the value changes, the place stays
        if size > threshold:
            capacity, threshold = capacity * 2, capacity * 3 // 2
            old, table = table, [[] for _ in range(capacity)]
            for entries in old:
                for moved in entries:  # the split keeps the chain's order
                    table[bucket_of(moved, capacity)].append(moved)
        table[bucket_of(key, capacity)].insert(0, key)
        size += 1
    return [key for entries in table for key in entries]


def _insertion(keys: list[str]) -> list[str]:
    return keys


class HashMap(dict):
    __java_order__ = staticmethod(java_hash_order)


class LinkedHashMap(dict):
    __java_order__ = staticmethod(_insertion)


class TreeMap(dict):
    __java_order__ = staticmethod(sorted)


def hashtable_order(keys: list[Any]) -> list[Any]:
    """Iteration order of a java.util.Hashtable that received these keys in this order: the table
    starts at 11 buckets and grows to twice its size plus one before a new entry would exceed
    three quarters of it; a new entry goes to the head of its bucket, a growth walks the old
    table from the highest bucket down putting each entry at the head of its new bucket, and the
    iteration runs from the highest bucket down, each chain from its head."""

    def bucket_of(key: Any, capacity: int) -> int:
        return (java_hash(key) & 0x7FFFFFFF) % capacity

    capacity, threshold, count = 11, 8, 0
    table: list[list[Any]] = [[] for _ in range(capacity)]
    for key in keys:
        bucket = bucket_of(key, capacity)
        if key in table[bucket]:
            continue  # put over an existing key: the value changes, the place stays
        if count >= threshold:
            capacity, threshold = capacity * 2 + 1, int((capacity * 2 + 1) * 0.75)
            old, table = table, [[] for _ in range(capacity)]
            for entries in reversed(old):
                for moved in entries:  # the head, the newest, first
                    table[bucket_of(moved, capacity)].insert(0, moved)
            bucket = bucket_of(key, capacity)
        table[bucket].insert(0, key)
        count += 1
    return [key for entries in reversed(table) for key in entries]


class Properties(dict):
    """java.util.Properties: a Hashtable, iterated in the table's own order."""

    __java_order__ = staticmethod(hashtable_order)

    def getProperty(self, key: str, default: str | None = None) -> str | None:
        value = self.get(key)
        return default if not isinstance(value, str) else value

    def stringPropertyNames(self) -> list[str]:
        """The keys whose value is a String, in the order of the Hashtable the JDK copies them
        into (a fresh table fed in this table's own order, so mostly the same order again)."""
        copied = Properties(
            {key: self[key] for key in hashtable_order(list(self)) if isinstance(self.get(key), str)}
        )
        return hashtable_order(list(copied))


class HashSet(list):
    """A java.util.HashSet. Insertion order is kept because bucket ties keep it."""

    __java_order__ = staticmethod(java_hash_order)

    def add(self, item: Any) -> bool:
        if item in self:
            return False
        self.append(item)
        return True

    def contains(self, item: Any) -> bool:
        return item in self


class LinkedHashSet(HashSet):
    __java_order__ = staticmethod(_insertion)


class TreeSet(HashSet):
    __java_order__ = staticmethod(sorted)


class JFloat(float):
    """A Java float value: printed by Float.toString, not Double.toString."""


class JavaEnum(str):
    """An enum constant. It prints its name. ``__constants__`` lists the class's constants in
    declaration order, which gives ``ordinal``."""

    __constants__: tuple[str, ...] = ()

    @property
    def ordinal(self) -> int:
        return type(self).__constants__.index(str(self))

    def __repr__(self) -> str:  # pragma: no cover
        return f"{type(self).__name__}.{self!s}"


# ---------------------------------------------------------------- beans


class Field(NamedTuple):
    """One Java field.

    ``json_name`` is the name Jackson writes, or None when Jackson never writes the field
    (``@JsonIgnore``, ``WRITE_ONLY``, ``@TableField(exist = false)`` without a getter, and
    so on). ``derived`` marks a getter-only property with no storage.
    """

    name: str
    java_type: str = "String"
    default: Any = None
    json_name: str | None = None
    format: str | None = None  # @JsonFormat pattern
    include: str = "always"  # always | non_null | non_empty
    derived: bool = False

    @property
    def out_name(self) -> str:
        return self.name if self.json_name is None else self.json_name


class JavaBean:
    """Base of every ported Java bean. Subclasses declare ``__fields__``."""

    __fields__: tuple[Field, ...] = ()

    def __init__(self, **values):
        for field in self.all_fields():
            if field.derived:
                continue
            setattr(self, field.name, field.default() if callable(field.default) else field.default)
        for name, value in values.items():
            setattr(self, name, value)

    __constraints__: tuple = ()  # (property, ((annotation, arguments), ...)) declared by this class alone

    @classmethod
    def all_constraints(cls) -> tuple:
        """The Bean Validation constraints of the class and its superclasses, the class's own
        first, each in declaration order."""
        return tuple(item for klass in cls.__mro__ for item in klass.__dict__.get("__constraints__", ()))

    @classmethod
    def all_fields(cls) -> tuple[Field, ...]:
        """Superclass fields first, then the subclass's, in declaration order.

        A subclass that redeclares a field (PageEntity marks pageNum WRITE_ONLY) replaces
        the inherited definition but keeps the inherited position.
        """
        definitions: dict[str, tuple[int, int, Field]] = {}
        for depth, klass in enumerate(cls.__mro__):  # depth 0 is the class itself
            for index, field in enumerate(klass.__dict__.get("__fields__", ())):
                definitions.setdefault(field.name, (depth, index, field))
        ordered = sorted(definitions.values(), key=lambda item: (-item[0], item[1]))
        return tuple(field for _, _, field in ordered)

    def to_json(self) -> Any:
        return _walk(self)

    def __repr__(self) -> str:  # pragma: no cover
        pairs = ", ".join(f"{f.name}={getattr(self, f.name, None)!r}" for f in self.all_fields())
        return f"{type(self).__name__}({pairs})"

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and self.__dict__ == other.__dict__

    def __hash__(self) -> int:
        return id(self)


class AjaxResult(HashMap):
    """common AjaxResult: a HashMap holding code and msg, plus optional extras."""

    def __init__(self, code: int = 200, msg: str = "操作成功", data: Any = None, total: int | None = None):
        items = {"code": code, "msg": msg}
        if data is not None:
            items["data"] = data
        if total is not None:
            items["total"] = total
        super().__init__(items)

    def put(self, key: str, value: Any) -> AjaxResult:
        self[key] = value
        return self

    @classmethod
    def success(cls, msg: Any = "操作成功", data: Any = None) -> AjaxResult:
        """AjaxResult.success(msg), success(data) or success(msg, data).  Java picks the overload by
        the argument's static type: a String is the message, anything else, a null included, the
        data (the ported code passes what a typed call would)."""
        if not isinstance(msg, str):
            msg, data = "操作成功", msg
        return cls(200, msg, data)

    @classmethod
    def success_total(cls, data: Any, total: int) -> AjaxResult:
        """success(Object data, int total): the overload Java picks for success("text", 1), as an int
        literal boxes to Object only when no overload takes it as it is."""
        return cls(200, "操作成功", data, total)

    @classmethod
    def warn(cls, msg: str) -> AjaxResult:
        return cls(601, msg)

    @classmethod
    def error(cls, msg: str = "操作失败", data: Any = None, *, code: int = 500) -> AjaxResult:
        return cls(code, msg, data)


class TableDataInfo(JavaBean):
    """common TableDataInfo: total, rows, code, msg in declaration order."""

    __fields__ = (
        Field("total", "long", 0, "total"),
        Field("rows", "List", list, "rows"),
        Field("code", "int", 0, "code"),
        Field("msg", "String", None, "msg"),
    )

    def __init__(
        self, rows=None, total: int = 0, code: int = 0, msg: str | None = None, *, localize: bool = False
    ):
        # TableDataInfo(List, int) localizes msg through "query.success"; TableDataInfo.build() does not.
        if localize:
            from fastbee.web.i18n import message

            msg = message("query.success")
            code = 200
        super().__init__(rows=[] if rows is None else rows, total=total, code=code, msg=msg)

    @classmethod
    def build(cls, rows=None, total: int = 0) -> TableDataInfo:
        return cls(rows=rows, total=total, code=200, msg="查询成功")


class R(JavaBean):
    """common R: code, msg, data. data is always present."""

    __fields__ = (
        Field("code", "int", 200, "code"),
        Field("msg", "String", "操作成功", "msg"),
        Field("data", "Object", None, "data"),
    )


# ---------------------------------------------------------------- date and number text

_TOKEN = re.compile(r"G+|y+|M+|d+|H+|h+|m+|s+|S+|E+|a|X+|Z+|''|'[^']+'|[^a-zA-Z']+")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _zone_text(offset: dt.timedelta, kind: str, n: int) -> str:
    """The offset as SimpleDateFormat writes it for X (hours only for one letter, Z for zero) or Z
    (the RFC 822 form).  Its seconds are cut off: the local mean time of Shanghai prints +08:05."""
    minutes = offset // dt.timedelta(minutes=1)
    if minutes == 0 and kind == "X":
        return "Z"
    sign = "-" if minutes < 0 else "+"
    hh, mm = f"{abs(minutes) // 60:02d}", f"{abs(minutes) % 60:02d}"
    if kind == "Z":
        return f"{sign}{hh}{mm}"
    return f"{sign}{hh}" if n == 1 else f"{sign}{hh}:{mm}" if n in (3, 5) else f"{sign}{hh}{mm}"


def format_date(moment: dt.datetime, pattern: str) -> str:
    """Format with a SimpleDateFormat pattern in the application timezone."""

    def token(match: re.Match) -> str:
        t = match.group(0)
        if t.startswith("'"):
            return t[1:-1]
        n = len(t)
        local = _at_app_tz(moment)
        year, month, day = _calendar_fields(local)
        if t[0] == "y":
            padded = f"{year:0{n}d}" if n > 1 else str(year)
            return padded if n < 2 else padded[-n:] if n < 4 else padded
        if t[0] == "M":  # three letters are the abbreviation, more the full name
            return (_MONTHS[month - 1] if n >= 4 else _MONTHS[month - 1][:3]) if n >= 3 else f"{month:0{n}d}"
        if t[0] == "d":
            return f"{day:0{n}d}"
        if t[0] == "H":
            return f"{local.hour:0{n}d}"
        if t[0] == "h":  # hour in am/pm, 1-12
            return f"{local.hour % 12 or 12:0{n}d}"
        if t[0] == "m":
            return f"{local.minute:0{n}d}"
        if t[0] == "s":
            return f"{local.second:0{n}d}"
        if t[0] == "S":
            return f"{local.microsecond // 1000:0{n}d}"
        if t[0] == "E":
            return _DAYS[local.weekday()] if n >= 4 else _DAYS[local.weekday()][:3]
        if t == "a":
            return "AM" if local.hour < 12 else "PM"
        if t[0] in "XZ":  # X +08, XX +0800, XXX +08:00 and repeat; Z +0800
            return _zone_text(local.utcoffset() or dt.timedelta(0), t[0], n)
        if t[0] == "G":
            return "AD"
        return t

    return _TOKEN.sub(token, pattern)


def iso_date(moment: dt.datetime) -> str:
    """Jackson's default for java.util.Date: SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSSX")."""
    local = _at_app_tz(moment)
    year, month, day = _calendar_fields(local)
    zone = _zone_text(local.utcoffset() or dt.timedelta(0), "X", 3)
    return f"{year:04d}-{month:02d}-{day:02d}T{local.hour:02d}:{local.minute:02d}:{local.second:02d}.{local.microsecond // 1000:03d}{zone}"


def iso_local(moment: dt.datetime) -> str:
    """Jackson's default for LocalDateTime, java.time's ISO_LOCAL_DATE_TIME: the fraction only
    when non-zero, and without its trailing zeros."""
    text = moment.isoformat(timespec="microseconds")
    return text.rstrip("0") if moment.microsecond else text[:-7]


# ---------------------------------------------------------------- serialization


_TEXTS: dict[type, Callable[[Any], Any]] = {}  # a class of another module and the text it prints as


def prints_as(cls: type, text: Callable[[Any], Any]) -> None:
    """Teach the writer how a class defined elsewhere prints: jdbc_types' LocalDateTime and SqlTime."""
    _TEXTS[cls] = text


def _walk(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int, float, Decimal, JavaEnum)):
        return value
    other = _TEXTS.get(type(value))
    if other is not None:
        return other(value)
    if isinstance(value, JavaBean):
        out = {}
        for field in value.all_fields():
            if field.json_name is None:
                continue
            item = getattr(value, field.name)
            if field.include == "non_null" and item is None:
                continue
            if field.include == "non_empty" and not item:
                continue
            out[field.out_name] = _leaf(item, field)
        return out
    if isinstance(value, dict):
        keys = list(value)
        order = getattr(type(value), "__java_order__", None)
        if order is not None:
            keys = order(keys)
        return {key: _walk(value[key]) for key in keys}
    if isinstance(value, (set, frozenset)):
        raise TypeError("use HashSet, LinkedHashSet or TreeSet for a Java Set so its order is kept")
    if isinstance(value, (list, tuple)):
        order = getattr(type(value), "__java_order__", None)
        items = order(list(value)) if order is not None else value
        return [_walk(item) for item in items]
    if isinstance(value, dt.datetime):
        return iso_date(value)
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode()  # Jackson writes a byte[] as base64
    return _walk(str(value))


def _leaf(item: Any, field: Field) -> Any:
    if isinstance(item, float) and field.java_type in ("float", "Float"):
        return JFloat(item)
    if isinstance(item, dt.datetime):
        if field.format:
            return format_date(item, field.format)
        return iso_local(item) if field.java_type == "LocalDateTime" else iso_date(item)
    if isinstance(item, dt.date):
        return format_date(item, field.format) if field.format else item.isoformat()
    return _walk(item)


_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _quote(text: str) -> str:
    out = ['"']
    for ch in text:
        out.append(_ESCAPES.get(ch, ch if ch >= " " else f"\\u{ord(ch):04x}"))
    out.append('"')
    return "".join(out)


json_string = _quote


def _emit(value: Any, out: list) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, str):
        out.append(_quote(value))
    elif isinstance(value, (int, Decimal)):
        out.append(str(value))
    elif isinstance(value, (JFloat, float)):
        text = java_float(value) if isinstance(value, JFloat) else java_double(value)
        out.append(
            _quote(text) if text in ("NaN", "Infinity", "-Infinity") else text
        )  # QUOTE_NON_NUMERIC_NUMBERS
    elif isinstance(value, dict):
        out.append("{")
        for i, (key, item) in enumerate(value.items()):
            out.append("," if i else "")
            out.append(_quote(str(key)) + ":")
            _emit(item, out)
        out.append("}")
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for i, item in enumerate(value):
            out.append("," if i else "")
            _emit(item, out)
        out.append("]")
    else:
        out.append(_quote(str(value)))


def dumps(value: Any) -> str:
    """Serialize like Jackson: compact, UTF-8, non-ASCII unescaped, key order as walked."""
    out: list = []
    _emit(_walk(value), out)
    return "".join(out)
