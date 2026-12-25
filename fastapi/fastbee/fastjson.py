"""fastjson2 2.0.53 as FastJson2JsonRedisSerializer uses it: WriteClassName on write, SupportAutoType on read.

Redis holds beans (the LoginUser session, SysConfig, SysDictData), strings and small numbers. The
rules below were read off the library itself (tests/test_fastjson_oracle.py):

- the properties of a bean come in Java String order, nulls are left out, and "@type" comes first
  on the root object and wherever the declared type is not the runtime type (Object, Number, an
  interface, a Map field that holds a HashMap);
- a Long that fits an int ends with L; Short, Byte, Double and Float get S, B, D, F only under a
  declared type that is not their own;
- a Set is written Set[...], every List and array as [...]; Date and LocalDateTime are
  "yyyy-MM-dd HH:mm:ss", a root Date is new Date(<millis>L);
- @JsonInclude(NON_EMPTY) on any field of the class or of a superclass leaves out the bean's
  empty Strings and its empty values of a few declared collection types (_FIELD_EMPTY), so
  BaseEntity's params drops every empty String of every domain bean: a user whose avatar is ""
  is stored without an avatar.  On the class itself it leaves out empty Strings, collections
  and maps of every declared kind but Iterable (_CLASS_EMPTY), and a subclass follows its
  superclass.  Arrays, an Object or CharSequence holding "", and nulls are never touched.

A bean's declared types come from its Field table. A plain int or float stands for an Integer or
a Double; where Java code keeps a Long, Short, Byte, Float or Double in an Object or Number,
wrap the value in the class of that name below.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import struct
import threading
from decimal import Decimal
from fractions import Fraction
from typing import Any, NamedTuple

from fastbee.app import aliases
from fastbee.web.convert import parse_date
from fastbee.web.errors import JavaError
from fastbee.web.jackson import (
    APP_TZ,
    HashMap,
    HashSet,
    JavaBean,
    JavaEnum,
    LinkedHashMap,
    TreeMap,
    java_double,
    java_float,
    json_string,
)
from fastbee.web.text import java_parse_double, java_parse_int, java_parse_long


class Long(int):
    """A java.lang.Long: keeps its L under any declared type."""


class Short(int):
    """A java.lang.Short: an S under any declared type but its own."""


class Byte(int):
    """A java.lang.Byte: a B under any declared type but its own."""


class BigInteger(int):
    """A java.math.BigInteger: digits only, under every declared type."""


class Double(float):
    """A java.lang.Double: a D under any declared type but its own."""


class Float(float):
    """A java.lang.Float: an F under any declared type but its own."""


class JSONObject(LinkedHashMap):
    """A com.alibaba.fastjson2.JSONObject: what an untyped parse makes of a {...}; with class
    names on it carries its own under any declared type but its own."""


_MAPS = {
    "HashMap": "java.util.HashMap",
    "LinkedHashMap": "java.util.LinkedHashMap",
    "TreeMap": "java.util.TreeMap",
    "JSONObject": "com.alibaba.fastjson2.JSONObject",
}
_MAP_CLASSES = {
    "HashMap": HashMap,
    "LinkedHashMap": LinkedHashMap,
    "TreeMap": TreeMap,
    "JSONObject": JSONObject,
}
_DATES = ("Date", "java.util.Date")
_VAGUE = ("Object", "Number", "Serializable", "Comparable", "")
_LOCAL_DATES = ("LocalDateTime", "java.time.LocalDateTime")


# ---------------------------------------------------------------- write


class _Options:
    """What one toJSONString call carries: the PropertyPreExcludeFilter's names, and whether
    class names are written."""

    def __init__(self):
        self.excludes: frozenset[str] = frozenset()
        self.class_names = True
        self.filtered = False


_options = threading.local()


def dumps(value: Any, excludes: Any = (), *, class_names: bool = True, filtered: bool = False) -> str:
    """JSON.toJSONString(value).  With ``class_names`` (the default) the WriteClassName feature is
    on, as the Redis serializer has it.  ``excludes`` names the properties and map keys a
    PropertyPreExcludeFilter leaves out, at every depth.  ``filtered`` says a PropertyPreFilter is
    among the filters, as the log aspect always has one: then an empty value is written whatever
    a @JsonInclude(NON_EMPTY) says (tests/test_fastjson_oracle.py)."""
    previous = getattr(_options, "current", None)
    options = _Options()
    options.excludes, options.class_names, options.filtered = frozenset(excludes), class_names, filtered
    _options.current = options
    try:
        return _text(value, "Object")
    finally:
        _options.current = previous


def _excluded(name: Any) -> bool:
    current = getattr(_options, "current", None)
    return current is not None and str(name) in current.excludes


def _class_names() -> bool:
    current = getattr(_options, "current", None)
    return current is None or current.class_names


def _filtered() -> bool:
    current = getattr(_options, "current", None)
    return current is not None and current.filtered


def _parts(declared: str) -> tuple[str, tuple[str, ...]]:
    """A declared type as (base, type arguments): Map<String,Object> -> ("Map", ("String", "Object"))."""
    base, _, rest = declared.strip().partition("<")
    if not rest:
        return base, ()
    args, current, depth = [], [], 0
    for char in rest:
        if char == "<":
            depth += 1
        elif char == ">":
            if depth == 0:
                break
            depth -= 1
        if char == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    args.append("".join(current).strip())
    return base, tuple(args)


def _text(value: Any, declared: str, field=None) -> str:
    base, args = _parts(declared)
    element = args[0] if args and args[0] not in ("?", "") else "Object"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):  # a JavaEnum prints its constant name
        return json_string(value)
    if isinstance(value, dt.datetime):
        if base in _DATES or base in _LOCAL_DATES or not _class_names():
            if field is not None and field.format:  # the @JsonFormat of the field wins, ms cut
                from fastbee.web.jackson import format_date

                return json_string(format_date(value, field.format))
            return json_string(_datetime_text(_local(value)))
        return f"new Date({_millis(value)}L)"
    if isinstance(value, Decimal):
        # measured: plain while the scale is not negative (1E-7 is 0.0000001), else BigDecimal.toString
        return format(value, "f") if value.as_tuple().exponent <= 0 else str(value)
    if isinstance(value, int):
        return _integer(value, base)
    if isinstance(value, float):
        return _real(value, base)
    if isinstance(value, JavaBean):
        return _bean(value, base)
    if isinstance(value, dict):
        return _map(value, base, args[1] if len(args) > 1 else "Object")
    if isinstance(value, HashSet):  # Set[...] only with class names: without them a plain array
        return (
            ("Set[" if _class_names() else "[")
            + ",".join(_text(item, element) for item in _ordered(value))
            + "]"
        )
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_text(item, element) for item in value) + "]"
    raise TypeError(f"cannot store {type(value).__name__} in Redis")


def _datetime_text(value: dt.datetime) -> str:
    """ObjectWriterImplDate: yyyy-MM-dd HH:mm:ss, and .SSS when the Date has a fraction of a second."""
    text = value.strftime("%Y-%m-%d %H:%M:%S")
    return text + f".{(value.microsecond // 1000):03d}" if value.microsecond else text


def _ordered(container: Any) -> list:
    order = getattr(type(container), "__java_order__", None)
    return order(list(container)) if order is not None else list(container)


def _integer(value: int, base: str) -> str:
    if not _class_names():
        return str(value)
    if isinstance(value, Long) or (type(value) is int and base in ("Long", "long")):
        return f"{value}L" if -(2**31) <= value < 2**31 else str(value)
    if isinstance(value, Short) and base not in ("Short", "short"):
        return f"{value}S"
    if isinstance(value, Byte) and base not in ("Byte", "byte"):
        return f"{value}B"
    return str(value)


def _real(value: float, base: str) -> str:
    # measured: a NaN or an infinite double or float is written as null, and keeps its suffix
    text = None if math.isfinite(value) else "null"
    single = isinstance(value, Float) or (type(value) is float and base in ("float", "Float"))
    text = _short_real(value, single) if text is None else text
    if not _class_names():
        return text
    if single:
        return text + "F" if isinstance(value, Float) and base != "Float" else text
    return (
        text + "D"
        if (isinstance(value, Double) and base != "Double") or (type(value) is float and base == "Object")
        else text
    )


def _short_real(value: float, single: bool) -> str:
    """What fastjson2 writes for a double or a float (measured over some two hundred thousand
    of each): the shortest decimal that reads back as the value, with a second digit when the
    shortest has but one (4.9E-324, not 5.0E-324), laid out as Double.toString lays it out.
    Jackson's own text of the same value, java_double, is not always the shortest."""
    if value == 0:
        return "-0.0" if math.copysign(1, value) < 0 else "0.0"
    target = _bits32(value) if single else value
    for count in range(1, 10 if single else 18):
        text = f"{value:.{count - 1}e}"
        if (_bits32(float(text)) if single else float(text)) == target:
            break
    if count == 1:
        text = f"{value:.1e}"
    mantissa, exponent = text.split("e")
    sign = "-" if mantissa[0] == "-" else ""
    digits = mantissa.lstrip("-").replace(".", "").rstrip("0") or "0"
    point = int(exponent) + 1
    if -3 < point <= 7:  # 1e-3 <= |x| < 1e7: plain, with a digit on each side of the point
        whole = digits[:point].ljust(point, "0") if point > 0 else "0"
        fraction = digits[point:] if point > 0 else "0" * -point + digits
        return sign + whole + "." + (fraction or "0")
    return sign + digits[0] + "." + (digits[1:] or "0") + "E" + str(point - 1)


def _bits32(value: float) -> int | None:
    try:
        return struct.unpack("<I", struct.pack("<f", value))[0]
    except OverflowError:
        return None


def _local(value: dt.datetime) -> dt.datetime:
    return (
        value.replace(tzinfo=dt.timezone(dt.timedelta(hours=8))) if value.tzinfo is None else value
    ).astimezone(APP_TZ)


def _millis(value: dt.datetime) -> int:
    return int(_local(value).timestamp() * 1000)


def _map(value: dict, base: str, item_type: str) -> str:
    runtime = type(value).__name__
    name = runtime if runtime in _MAPS else "HashMap"
    body = ",".join(  # a null value is left out: no caller sets WriteMapNullValue
        f"{json_string(str(key))}:{_text(value[key], item_type)}"
        for key in _ordered(value)
        if not _excluded(key) and value[key] is not None
    )
    if _class_names() and not _filtered() and base != name:  # under a filter a Map loses its class name
        return '{"@type":"' + _MAPS[name] + '"' + ("," + body if body else "") + "}"
    return "{" + body + "}"


def _bean(value: JavaBean, base: str) -> str:
    hidden, blind, class_include = set(), set(), None
    for klass in type(value).__mro__:
        hidden.update(klass.__dict__.get("__fastjson_hidden__", ()))
        blind.update(klass.__dict__.get("__fastjson_blind__", ()))
        class_include = klass.__dict__.get("__json_include__") or class_include
    fields = value.all_fields()
    if _filtered():
        # measured: a class annotation leaves String, Collection, Set, Map and Iterable empties
        # out, but not a List's; a field annotation leaves nothing out
        drops = _CLASS_EMPTY_FILTERED if class_include == "non_empty" else ()
    else:
        drops = (
            _CLASS_EMPTY
            if class_include == "non_empty"
            else _FIELD_EMPTY
            if any(field.include == "non_empty" for field in fields)
            else ()
        )
    members = []
    for field in fields:
        if field.name in hidden or field.name in blind or _excluded(field.name):
            continue
        item = getattr(value, field.name)
        if item is None or _left_out(item, field, drops):
            continue
        members.append((field.out_name, _text(item, field.java_type, field)))
    members.sort()  # the getters' names, in Java String order
    body = ",".join(f"{json_string(name)}:{text}" for name, text in members)
    if _class_names() and base != type(value).__name__:
        return "{" + '"@type":' + json_string(type(value).__java_name__) + ("," + body if body else "") + "}"
    return "{" + body + "}"


_STRINGS_AND_COLLECTIONS = "String ArrayList LinkedList Vector Stack AbstractList Collection Set HashSet SortedSet NavigableSet Queue Deque".split()
_CLASS_EMPTY = frozenset(
    _STRINGS_AND_COLLECTIONS + "List Map HashMap TreeMap LinkedHashMap SortedMap AbstractMap".split()
)
_FIELD_EMPTY = frozenset(_STRINGS_AND_COLLECTIONS)
_CLASS_EMPTY_FILTERED = (_CLASS_EMPTY - {"ArrayList", "List"}) | {"Iterable"}


def _left_out(item: Any, field: Any, drops: frozenset[str]) -> bool:
    """Under @JsonInclude(NON_EMPTY): an empty value whose declared type fastjson2 drops (measured,
    tests/test_fastjson_oracle.py: a List survives when only a field carries the annotation)."""
    kind, _, args = field.java_type.partition("<")
    kind = kind.strip().rpartition(".")[2]
    if drops and _filtered() and kind in ("ArrayList", "List") and "?" in args:
        return isinstance(item, (dict, list)) and len(item) == 0  # a List of a wildcard is left out too
    if kind not in drops:
        return False
    if kind == "String":
        return type(item) is str and item == ""
    return isinstance(item, (dict, list)) and len(item) == 0


# ---------------------------------------------------------------- read


class _Number:
    __slots__ = ("suffix", "text")

    def __init__(self, text: str, suffix: str):
        self.text, self.suffix = text, suffix


class _StoredDate:
    __slots__ = ("millis",)

    def __init__(self, millis: int):
        self.millis = millis


class _StoredSet(list):
    pass


_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


class _Reader:
    def __init__(self, text: str):
        self.text, self.pos = text, 0

    def space(self) -> None:
        while self.pos < len(self.text) and self.text[self.pos] in " \t\r\n":
            self.pos += 1

    def value(self) -> Any:
        self.space()
        text, pos = self.text, self.pos
        if pos >= len(text):
            raise ValueError("fastjson2: unexpected end of text")
        if text[pos] == "{":
            return self.object()
        if text[pos] == "[":
            self.pos += 1
            return self.elements()
        if text[pos] == '"':
            return self.string()
        if text.startswith("Set[", pos):
            self.pos += 4
            return _StoredSet(self.elements())
        if text.startswith("new Date(", pos):
            end = text.index(")", pos)
            self.pos = end + 1
            return _StoredDate(int(text[pos + 9 : end].rstrip("L")))
        for word, literal in (("null", None), ("true", True), ("false", False)):
            if text.startswith(word, pos):
                self.pos += len(word)
                return literal
        match = _NUMBER.match(text, pos)
        if match is None:
            raise ValueError(f"fastjson2: cannot read {text[pos : pos + 20]!r}")
        exponent = _EXPONENT.search(match.group())
        if exponent is not None:  # readNumber0 refuses a large exponent whatever the type
            _read_exponent(exponent.group(2), exponent.group(1) == "-")
        self.pos = match.end()
        suffix = text[self.pos] if self.pos < len(text) and text[self.pos] in "LSBDF" else ""
        self.pos += len(suffix)
        return _Number(match.group(), suffix)

    def string(self) -> str:
        text, pos = self.text, self.pos
        end = pos + 1
        while text[end] != '"' or text[end - 1] == "\\":
            end += 1
        self.pos = end + 1
        return json.loads(text[pos : end + 1])

    def object(self) -> dict:
        self.pos += 1
        members: dict[str, Any] = {}
        self.space()
        if self.text[self.pos] == "}":
            self.pos += 1
            return members
        while True:
            self.space()
            key = self.string()
            self.pos = self.text.index(":", self.pos) + 1
            members[key] = self.value()
            self.space()
            char = self.text[self.pos]
            self.pos += 1
            if char == "}":
                return members
            if char != ",":
                raise ValueError(f"fastjson2: expected , or }} at {self.pos - 1}")

    def elements(self) -> list:
        self.space()
        if self.text[self.pos] == "]":
            self.pos += 1
            return []
        items = []
        while True:
            items.append(self.value())
            self.space()
            char = self.text[self.pos]
            self.pos += 1
            if char == "]":
                return items
            if char != ",":
                raise ValueError(f"fastjson2: expected , or ] at {self.pos - 1}")


def loads(text: str | bytes | None, expected: Any = None) -> Any:
    """JSON.parseObject(text, expected, JSONReader.Feature.SupportAutoType). ``expected`` is the
    Java class, or its name, of the stored value; without it the text's own types decide.  A null
    or empty text is no JSON at all: the jar answers null, as its reader reaches the end."""
    if text is None or (isinstance(text, str) and text == "") or (isinstance(text, bytes) and text == b""):
        return None
    reader = _Reader(text.decode() if isinstance(text, bytes) else text)
    node = reader.value()
    declared = (
        expected if isinstance(expected, str) else expected.__name__ if expected is not None else "Object"
    )
    return _build(node, declared)


def _build(node: Any, declared: str) -> Any:
    base, args = _parts(declared)
    element = args[0] if args and args[0] not in ("?", "") else "Object"
    if isinstance(node, _Number):
        return _number_into(node, base)
    if isinstance(node, _StoredDate):
        return dt.datetime.fromtimestamp(node.millis / 1000, APP_TZ).replace(tzinfo=None)
    if isinstance(node, _StoredSet):
        return HashSet(_build(item, element) for item in node)  # nextIfSet reads a java.util.HashSet
    scalar_takes_container = isinstance(node, (dict, list)) and base in _SCALARS
    if isinstance(node, list) and not scalar_takes_container:
        return [_build(item, element) for item in node]
    if isinstance(node, dict) and not scalar_takes_container:
        type_name = node.get("@type")
        if isinstance(type_name, str) and type_name.startswith("["):  # {"@type":"[O","@value":[...]}
            return [
                _build(item, type_name[1:] if type_name[1:] not in ("O", "") else "Object")
                for item in node.get("@value", [])
            ]
        if isinstance(type_name, str) and type_name.rsplit(".", 1)[-1] in _MAPS:
            return _MAP_CLASSES[type_name.rsplit(".", 1)[-1]](
                {key: _build(item, "Object") for key, item in node.items() if key != "@type"}
            )
        bean_class = _bean_class(type_name if isinstance(type_name, str) else base)
        if bean_class is not None:
            return _fill(bean_class(), node)
        if not isinstance(
            type_name, str
        ):  # a plain {...}: a JSONObject under an Object, or the field's own map class
            kind = {"HashMap": HashMap, "TreeMap": TreeMap}.get(base) or (
                JSONObject if base in _VAGUE else LinkedHashMap
            )
            return kind(
                {key: _build(item, args[1] if len(args) > 1 else "Object") for key, item in node.items()}
            )
        raise ValueError(f"fastjson2: unknown type {type_name}")
    if isinstance(node, (dict, list)):
        return _container_into_scalar(node, base)
    if node is None:
        return _PRIMITIVE_DEFAULTS.get(base)  # a primitive keeps its default where a wrapper is null
    if isinstance(node, bool):
        return ("true" if node else "false") if base == "String" else _true_false_into(node, base)
    if isinstance(node, str):
        if base in _DATES or base in _LOCAL_DATES:
            return parse_date(node)
        enum_class = _class_of(base)
        if isinstance(enum_class, type) and issubclass(enum_class, JavaEnum):
            return enum_class(node)
        if base in _SCALARS and base != "String":
            return _from_text(node, base)
        return node
    raise ValueError(f"fastjson2: cannot read {node!r} as {declared}")


class JSONException(JavaError):
    """com.alibaba.fastjson2.JSONException: a value the reader cannot turn into the field's type.
    Where the jar's message carries the reader's offset into the text, the port's carries the
    words before it (tests/test_fastjson_oracle.py compares those it can)."""

    def __init__(self, message: str):
        super().__init__(message, "com.alibaba.fastjson2.JSONException")


class NumberFormatException(JavaError):
    """java.lang.NumberFormatException out of the reader's own parsing of a number's text."""

    def __init__(self, message: str | None):
        super().__init__(message, "java.lang.NumberFormatException")


_INTEGRAL_BITS = {
    "int": 32,
    "Integer": 32,
    "long": 64,
    "Long": 64,
    "short": 16,
    "Short": 16,
    "byte": 8,
    "Byte": 8,
}
_REALS = ("Double", "double", "Float", "float", "BigDecimal")
_SCALARS = frozenset(_INTEGRAL_BITS) | set(_REALS) | {"Boolean", "boolean", "String"}
_PRIMITIVE_DEFAULTS = {
    "int": 0,
    "long": 0,
    "short": 0,
    "byte": 0,
    "double": 0.0,
    "float": 0.0,
    "boolean": False,
}
_INT_MIN, _INT_MAX = -(2**31), 2**31 - 1
_LONG_MIN, _LONG_MAX = -(2**63), 2**63 - 1
_MAX_EXP = 2047  # JSONReader.MAX_EXP
# what the readers' number scanners take: a sign, digits, a fraction, an exponent
_SCANNED = re.compile(r"([+-]?)([0-9]*)(?:\.([0-9]*))?(?:[eE]([+-]?)([0-9]*))?")
# what the default NumberFormat reads: a minus and digits, with grouping separators anywhere
_GROUPED = re.compile(r"(-?)([0-9][0-9,]*)")
_INT_TEXT = re.compile(r"-?[0-9]+")
# the exponent a JSON number was written with: its sign and its digits
_EXPONENT = re.compile(r"[eE]([+-]?)([0-9]+)")
_WORDS = ("null", "true", "false")


def _narrow(value: int, bits: int) -> int:
    """Java's narrowing integer conversion: the low bits, the top one read as the sign."""
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >= 1 << (bits - 1) else value


def _cast_double(value: float, bits: int) -> int:
    """Java's (int) or (long) cast of a double: NaN is 0, a value out of range is the nearest
    bound, the rest is truncated toward zero."""
    if value != value:
        return 0
    low, high = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    if value >= high:
        return high
    return low if value <= low else int(value)


def _number_into(node: _Number, base: str) -> Any:
    """A JSON number read into a field: under Object or Number the text keeps its own type
    (JSONReader.getNumber: an int or a long, a bare decimal a BigDecimal, a decimal written with
    an exponent a Double); into a boolean only a whole 1 is true (readBoolValue: 1.0, 1e0 and 1L
    are not); else the field's reader takes it as it takes a quoted one."""
    text = node.text
    if base in _VAGUE:
        if node.suffix in ("D", "F"):
            return {"D": Double, "F": Float}[node.suffix](node.text)
        exponent = _EXPONENT.search(text)
        if "." in text or exponent is not None:
            value = Decimal(node.text)  # BigDecimal.valueOf: no negative zero, whatever the sign
            if exponent is not None and int((exponent.group(1) or "") + (exponent.group(2) or "0")) != 0:
                try:
                    return Double(
                        float(value.copy_abs() if value == 0 else value)
                    )  # parseDouble(plain + "E" + exponent)
                except OverflowError:
                    return Double(-math.inf if value < 0 else math.inf)
            return value.copy_abs() if value == 0 else value
        if node.suffix in ("L", "S", "B"):
            return {"L": Long, "S": Short, "B": Byte}[node.suffix](node.text)
        value = int(text)
        return Long(value) if value == _INT_MIN else value  # getNumber: the minimum int comes out a Long
    if base in ("Boolean", "boolean"):
        return not node.suffix and _INT_TEXT.fullmatch(text) is not None and int(text) == 1
    if base == "String":
        return _number_text(node)
    if base == "BigInteger":
        return BigInteger(int(text))
    if base not in _SCALARS:
        return int(text)  # a number type of the port's own: the number itself
    return _from_text(text, base)


def _true_false_into(node: bool, base: str) -> Any:
    """A JSON true or false read into a number field: 1 and 0, in the field's own kind."""
    if base in _INTEGRAL_BITS:
        return int(node)
    if base in ("double", "Double", "float", "Float"):
        return float(node)
    if base == "BigDecimal":
        return Decimal(int(node))
    return node


class _Scanned(NamedTuple):
    """What readNumber0 made of the text inside quotes."""

    kind: str  # null | bool | number | string
    negative: bool = False
    value: int = 0  # the digits read, the fraction's appended to the whole's
    scale: int = 0  # how many of them are the fraction's
    exponent: int = 0
    real: bool = False  # a fraction or an exponent was marked: a decimal, not an int
    digits: int = 0  # how many digits were read, the fraction's included
    truth: bool = False
    was_null: bool = False


def _tokenize(text: str) -> tuple[re.Match, str | None]:
    """The number the readers' scanner takes from the start of a quoted text, and the word it
    falls back on when the text does not begin with a number at all."""
    matched = _SCANNED.match(text)
    word = None
    if not matched.group():
        word = next((candidate for candidate in _WORDS if text.startswith(candidate)), None)
    return matched, word


def _read_exponent(exponent_text: str, negative: bool) -> int:
    """An exponent as the scanners accumulate its digits: past MAX_EXP it is refused at once,
    with the digits read so far."""
    exponent = 0
    for char in exponent_text:
        exponent = exponent * 10 + int(char)
        if exponent > _MAX_EXP:
            raise JSONException(f"too large exp value : {exponent}")
    return -exponent if negative else exponent


def _scan(text: str) -> _Scanned:
    """JSONReaderUTF16.readNumber0 over the text inside quotes: an empty text is null; a sign,
    digits, a fraction and an exponent make a number; a text that does not begin with one may be
    one of the three words; anything else, or anything after a word, is a string."""
    if not text:
        return _Scanned("null", was_null=True)
    matched, word = _tokenize(text)
    sign, whole, fraction, exponent_sign, exponent_text = matched.groups()
    exponent = _read_exponent(exponent_text or "", exponent_sign == "-")
    if matched.end() + len(word or "") != len(text):  # something follows inside the quotes
        return _Scanned("string", was_null=word == "null")
    if not whole and not fraction and not exponent_text:
        if word is None:
            raise JSONException("illegal input error")  # a lone sign, dot or exponent marker
        return _Scanned("null" if word == "null" else "bool", truth=word == "true")
    return _Scanned(
        "number",
        sign == "-",
        int((whole + (fraction or "")) or "0"),
        len(fraction or ""),
        exponent,
        fraction is not None or exponent_text is not None,
        len(whole) + len(fraction or ""),
    )


def _exact(negative: bool, digits: int, scale: int, exponent: int) -> Decimal:
    """The decimal a number's digits, fraction and exponent spell, with no rounding."""
    return Decimal((negative, tuple(int(char) for char in str(digits)), exponent - scale))


def _single_decimal(value: Decimal) -> float:
    """The float nearest to an exact decimal, rounded once: through the nearest double a value
    could be rounded twice, so that float and its two neighbours are weighed against the value
    (ties to the even one)."""
    if not value:
        return 0.0
    wide = float(value)  # the nearest double; infinite past its range
    if not math.isfinite(wide):
        return wide
    exact = Fraction(value)
    nearest = _to_single(wide)
    if not math.isfinite(nearest) or nearest == 0:
        return nearest
    packed = _bits32(nearest)
    if packed & 0x7FFFFFFF == 0x7F7FFFFF:
        return nearest  # the top float: the neighbour above is not a number
    candidates = [
        item
        for bits in range(packed - 1, packed + 2)
        if math.isfinite(item := struct.unpack("<f", struct.pack("<I", bits))[0])
    ]
    return min(candidates, key=lambda item: (abs(Fraction(item) - exact), _bits32(item) & 1))


def _to_single(value: float) -> float:
    """The float nearest to the double, widened again; infinite past the range where one
    rounds to the top float, as Java's (float) cast and Float.parseFloat are."""
    bits = _bits32(value)
    return math.copysign(math.inf, value) if bits is None else struct.unpack("<f", struct.pack("<I", bits))[0]


def _whole_into(negative: bool, value: int, wide: bool) -> int:
    """Whole digits as readInt32 and readInt64 take them: a long's worth is itself; an int's
    worth comes from getInt32Value once the fast reader overflows, which gives the low word of
    what lies under 32 bits (negated with Java's wrap, so "-2147483649" is 2147483647), calls
    an overflow what a long cannot shrink to an int, and an illegal number what is bigger
    than long."""
    signed = -value if negative else value
    if wide:
        if _LONG_MIN <= signed <= _LONG_MAX:
            return signed
    elif value < 2**32 and value & 0xFFFFFFFF != 0x80000000:
        low = _narrow(value, 32)
        return _narrow(-low if negative else low, 32)
    elif _LONG_MIN <= signed <= _LONG_MAX:
        if not _INT_MIN <= signed <= _INT_MAX:
            raise JSONException(f"integer overflow {signed}")
        return signed
    raise JSONException("illegal number")  # a BigInteger the field cannot hold exactly


def _decimal_into_whole(scan: _Scanned, wide: bool) -> int:
    """A decimal read into an int or a long field: more than 38 digits make it a BigDecimal the
    field must hold exactly; otherwise, without an exponent, the integer part of its BigDecimal
    (the low word when too big); with one the double it is parsed to, cast as Java casts it."""
    if scan.digits > 38:
        exact = _exact(scan.negative, scan.value, scan.scale, 0)
        if exact != exact.to_integral_value() or not (
            _LONG_MIN <= exact <= _LONG_MAX if wide else _INT_MIN <= exact <= _INT_MAX
        ):
            raise JSONException("illegal number")  # intValueExact and longValueExact
        return int(exact)
    if scan.exponent == 0:
        whole = scan.value // 10**scan.scale
        return _narrow(-whole if scan.negative else whole, 64 if wide else 32)
    return _cast_double(
        float(_exact(scan.negative, scan.value, scan.scale, scan.exponent)), 64 if wide else 32
    )


def _is_number(text: str) -> bool:
    """IOUtils.isNumber: digits, with a sign allowed only in front."""
    return all("0" <= char <= "9" or (char in "+-" and index == 0) for index, char in enumerate(text))


def _type_utils_whole(text: str, wide: bool) -> int:
    """TypeUtils.toIntValue and toLongValue over a text the number reader did not take: a
    number grouped the way the default NumberFormat reads it, which stops at the first
    character it cannot read (so any three characters begin there, and "0b1" is 0); the rest is
    a parse error."""
    if not text or text == "null":
        return 0
    if text.rfind(",") == len(text) - 4 and "." not in text:
        if grouped := _GROUPED.match(text):
            digits = grouped.group(2).replace(",", "")
            value = int(digits) if len(digits) <= 18 else _cast_double(float(digits), 64)
            return _narrow(-value if grouped.group(1) else value, 64)
    if _is_number(text):
        return _narrow(int(text), 64)
    raise JSONException("parseLong error " + text if wide else "parseInt error, " + text)


def _text_into_whole(text: str, base: str) -> int:
    """JSONReader.toInt32 and toInt64: a number's text or a thousands-separated one through
    TypeUtils; anything else is a parse error naming the text."""
    bits = _INTEGRAL_BITS[base]
    if _is_number(text) or text.rfind(",") == len(text) - 4:
        return _narrow(_type_utils_whole(text, bits == 64), bits)
    raise JSONException(
        "parseLong error, value : " + text if bits == 64 else "parseInt error, value : " + text
    )


def _from_text(text: str, base: str) -> Any:
    """A string read into a number or boolean field, as the fastjson2 readers read one (the
    2.0.53 source; measured in tests/test_fastjson_oracle.py)."""
    if base in ("Boolean", "boolean"):
        return _bool_from_text(text, base == "boolean")
    if base == "BigDecimal":
        return _decimal_from_text(text)
    if base in ("Float", "float", "Double", "double"):
        return _real_from_text(text, base in ("Float", "float"))
    bits = _INTEGRAL_BITS[base]
    scan = _scan(text)
    if scan.kind == "null":
        return _PRIMITIVE_DEFAULTS.get(base)
    if scan.kind == "bool":
        return int(scan.truth)
    if scan.kind == "string":
        if scan.was_null and base not in _PRIMITIVE_DEFAULTS:
            return None  # readInt32 and readInt64 give null for anything the scanner marked null
        return _text_into_whole(text, base)
    # an int's worth first (a long's for a long field), then the narrowing a short or a byte field takes
    wide = bits == 64
    if scan.real:
        return _narrow(_decimal_into_whole(scan, wide), bits)
    return _narrow(_whole_into(scan.negative, scan.value, wide), bits)


def _bool_from_text(text: str, primitive: bool) -> bool | None:
    """readBoolValue over a string: one character is 1, Y, 0 or N; a word is true, false, null
    or nothing (ignoring case); anything else cannot be converted."""
    if len(text) == 1:
        if text in "1Y":
            return True
        if text in "0N":
            return False
        raise JSONException(f"can not convert to boolean : {text}")
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    if not text or text.lower() == "null":
        return False if primitive else None
    raise JSONException(f"can not convert to boolean : {text}")


def _render(node: Any) -> str:
    """The JSON text of a container the reader parsed, as a Map's or a List's toString shows it."""
    if isinstance(node, _Number):
        return node.text + node.suffix
    if isinstance(node, bool) or node is None or isinstance(node, (int, float, str)):
        return json.dumps(node, ensure_ascii=False)
    if isinstance(node, dict):
        return "{" + ",".join(f"{json_string(key)}:{_render(item)}" for key, item in node.items()) + "}"
    return "[" + ",".join(_render(item) for item in node) + "]"


def _unread(text: str, end: int) -> str:
    """The reader's own report of a text it could not take whole: where it stopped (the jar's
    message goes on with the offset, so only its beginning is compared)."""
    return f"offset {end}, character {text[end] if end < len(text) else ''}"


def _real_from_text(text: str, single: bool) -> float | None:
    """A string read into a double or a float field, as readDoubleValue and readFloatValue read
    one: the words null, true, false and NaN; else a number the scanner takes whole, rounded
    once to the field's width.  A text the scanner does not take whole leaves the reader inside
    it and the object fails (measured).  A number without a digit before its exponent is
    refused by the parse of its text in a double field, and is a zero in a float one; without
    any digit nothing valid was read."""
    if not text or text == "null":
        return None
    if text == "true":
        return 1.0
    if text == "false":
        return 0.0
    if text == "NaN":
        return float("nan")
    matched, _ = _tokenize(text)
    sign, whole, fraction, exponent_sign, exponent_text = matched.groups()
    fraction = fraction or ""
    exponent = _read_exponent(exponent_text or "", exponent_sign == "-")
    if matched.end() != len(text):
        raise JSONException("illegal fieldName input, " + _unread(text, matched.end()))
    if not whole and not fraction:
        if not exponent_text:
            raise JSONException("illegal input error")
        if not single:
            raise NumberFormatException(f'For input string: "{matched.group()}"')
        # measured: the float reader multiplies a zero mantissa by the power of ten
        return 0.0 if exponent < 128 else float("inf")
    value = _exact(sign == "-", int(whole + fraction), len(fraction), exponent)
    if not single:
        return 0.0 if value == 0 else float(value)  # measured: a double field reads "-0" as 0.0
    if value == 0:
        return -0.0 if sign == "-" and -128 < len(fraction) - exponent < 128 else 0.0
    return _single_decimal(value)


def _decimal_from_text(text: str) -> Decimal | None:
    """A string read into a BigDecimal field, as readBigDecimal reads one: an empty text or
    null; true and false as one and zero; a number the scanner takes whole with the digits and
    the scale its text gives them (not the double an int field would get); any other text is
    refused."""
    if not text or text == "null":
        return None
    if text == "true":
        return Decimal(1)
    if text == "false":
        return Decimal(0)
    matched, _ = _tokenize(text)
    sign, whole, fraction, exponent_sign, exponent_text = matched.groups()
    fraction = fraction or ""
    exponent = _read_exponent(exponent_text or "", exponent_sign == "-")
    if matched.end() != len(text):
        # TypeUtils.toBigDecimal refuses the text, or the reader is left inside it
        raise JSONException(_unread(text, matched.end()))
    if not whole and not fraction and not exponent_text:
        raise JSONException("illegal input error")
    if not whole and not fraction:
        raise NumberFormatException(None)  # new BigDecimal over a number without a digit
    digits = int(whole + fraction)
    if exponent == 0 and digits:
        value = _exact(sign == "-", digits, len(fraction), 0)  # BigDecimal.valueOf(unscaled, scale)
        return abs(value) if value == 0 else value  # a BigDecimal has no negative zero
    value = Decimal(matched.group())  # new BigDecimal(text)
    return abs(value) if value == 0 else value


def _number_text(node: _Number) -> str:
    """A JSON number read into a String field (getString): a whole number its own text, a
    decimal without an exponent the text of its BigDecimal, one with an exponent what
    Double.toString writes."""
    text = node.text
    if "e" not in text.lower():
        return str(abs(value)) if (value := Decimal(text)) == 0 else str(value)
    value = float(text)
    return "0.0" if value == 0 else java_double(value)


def java_float_value(value: float) -> float:
    """The float nearest to the value, widened again (what a Float field holds)."""

    return struct.unpack("<f", struct.pack("<f", value))[0]


def _java_int_value(node: _Number) -> int:
    """Number.intValue() of a number parsed without a field's type (an int, a long, a BigDecimal
    or a double): the integer part in an int's bits, whatever its size."""
    return _narrow(int(Decimal(node.text)), 32)


def _container_into_scalar(node: Any, base: str) -> Any:
    """An object or an array read into a scalar field (measured): a String keeps its JSON text;
    an int takes an object as 0 (an int of its "val" when that is a number) and an array's one
    number or numeral, refusing the rest; a long takes an int of a "val" too and refuses every
    array; a double or a float is null for an empty one; a BigDecimal the same, or an object's
    "value"; a boolean is what an array's one element is, and a syntax error for an object."""
    if base == "String":
        return _render(node)
    if base in ("Boolean", "boolean"):
        if isinstance(node, dict):
            raise JSONException("syntax error : {")
        if not node:
            raise JSONException("syntax error : ]")
        value = _build(node[0], base)
        if len(node) != 1:
            raise JSONException("not closed square brackets, expect ] but found : [")
        return value
    if base in ("double", "Double", "float", "Float", "BigDecimal"):
        if base == "BigDecimal" and isinstance(node, dict):
            for key in ("value", "$numberDecimal"):
                taken = node.get(key)
                if isinstance(taken, _Number):
                    return _number_into(taken, "BigDecimal")
                if isinstance(taken, str):
                    return _decimal_from_text(taken)
            raise JSONException("can not cast to decimal " + _render(node))
        if node:
            raise JSONException(
                "offset 0, character " + _render(node)[0]
            )  # only an empty one is read as null
        return None
    if isinstance(node, dict):
        taken = node.get("val")
        if isinstance(taken, _Number):
            return _narrow(_java_int_value(taken), _INTEGRAL_BITS[base])
        if _INTEGRAL_BITS[base] == 64:
            raise JSONException("parseLong error, value : " + _render(node))
        return 0
    if len(node) == 1:
        taken = node[0]
        if isinstance(taken, _Number):
            return _narrow(_java_int_value(taken), _INTEGRAL_BITS[base])
        if isinstance(taken, str) and _INT_TEXT.fullmatch(taken):
            return _narrow(int(taken), 32)  # Integer.parseInt, an int whatever the field
    raise JSONException("parseLong error, field : value " + _render(node))


_KNOWN_TYPES: dict[str, type] = {}  # classes outside fastbee.app that a test stores under their own name


def _class_of(name: str) -> type | None:
    if name in _KNOWN_TYPES:
        return _KNOWN_TYPES[name]
    try:
        return aliases.resolve(name)
    except KeyError:
        return None


def _bean_class(name: str) -> type | None:
    cls = _class_of(name)
    return cls if isinstance(cls, type) and issubclass(cls, JavaBean) else None


def _fill(bean: JavaBean, members: dict) -> JavaBean:
    fields = {field.name: field for field in bean.all_fields() if not field.derived}
    for name, node in members.items():
        field = fields.get(name)
        if field is None:
            continue  # a getter-only property or an unknown name: fastjson2 passes over it
        setattr(bean, field.name, _build(node, field.java_type))
    return bean


# ---------------------------------------------------------------- JSONObject getters
# JSONObject.getXxx over a member of an untyped tree (2.0.53, JSONObject.java; measured by the
# `getters` mode of tests/oracle/Fastjson2Oracle.java).


def _class_name(value: Any) -> str:
    """The runtime class of a tree value, as value.getClass() names it."""
    if isinstance(value, bool):
        return "class java.lang.Boolean"
    if isinstance(value, Float):
        return "class java.lang.Float"
    if isinstance(value, float):
        return "class java.lang.Double"
    if isinstance(value, int):
        for kind, name in ((Byte, "java.lang.Byte"), (Short, "java.lang.Short"), (Long, "java.lang.Long")):
            if isinstance(value, kind):
                return "class " + name
        if isinstance(value, BigInteger) or not _LONG_MIN <= value <= _LONG_MAX:
            return "class java.math.BigInteger"
        return "class java.lang.Integer"
    if isinstance(value, Decimal):
        return "class java.math.BigDecimal"
    if isinstance(value, str):
        return "class java.lang.String"
    if isinstance(value, list):
        return "class com.alibaba.fastjson2.JSONArray"
    if isinstance(value, dict):
        return "class " + _MAPS.get(type(value).__name__, "java.util.LinkedHashMap")
    return "class " + type(value).__name__


def _int_value(value: Any) -> int:
    """Number.intValue(): the low 32 bits of an integer, a truncated and clamped real."""
    if isinstance(value, float):
        return _cast_double(value, 32)
    return _narrow(int(value), 32)


def _long_value(value: Any) -> int:
    if isinstance(value, float):
        return _cast_double(value, 64)
    return _narrow(int(value), 64)


def _double_value(value: Any) -> float:
    """Number.doubleValue(): out of the double's range an infinity."""
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def _blank_word(value: str) -> bool:
    return value == "" or value.lower() == "null"


def get_string(obj: dict, key: str) -> str | None:  # noqa: N802
    """JSONObject.getString: a String as it is, a Boolean or a Number by toString, the rest
    as its JSON text."""
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return java_float(value) if isinstance(value, Float) else java_double(value)
    if isinstance(value, Decimal):
        return str(value)  # BigDecimal.toString(): plain within four orders of unity, else E
    return dumps(value, class_names=False)


def get_integer(obj: dict, key: str) -> int | None:  # noqa: N802
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float, Decimal)):
        return _int_value(value)
    if isinstance(value, str):
        if _blank_word(value):
            return None
        if "." in value:
            return _cast_double(java_parse_double(value), 32)
        return java_parse_int(value)
    raise JSONException("Can not cast '" + _class_name(value) + "' to Integer")


def get_long(obj: dict, key: str) -> int | None:  # noqa: N802
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float, Decimal)):
        return _long_value(value)
    if isinstance(value, str):
        if _blank_word(value):
            return None
        if "." in value:
            return _cast_double(java_parse_double(value), 64)
        return java_parse_long(value)
    raise JSONException("Can not cast '" + _class_name(value) + "' to Long")


def get_double(obj: dict, key: str) -> float | None:  # noqa: N802
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        return None if _blank_word(value) else java_parse_double(value)
    if isinstance(value, bool):
        raise JSONException("Can not cast '" + _class_name(value) + "' to Double")
    if isinstance(value, (int, float, Decimal)):
        return value if type(value) is float else _double_value(value)
    raise JSONException("Can not cast '" + _class_name(value) + "' to Double")


_DECIMAL_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _decimal_of_text(text: str) -> Decimal | None:
    """TypeUtils.toBigDecimal(String): null for a null, empty or "null" text.  A text of at most
    20 characters made of a minus, digits and one point is valueOf(unscaled, scale), so "." is 0;
    any other is new BigDecimal(text), which refuses everything but a sign, digits, a point and
    an exponent with a message-less NumberFormatException.  A BigDecimal has no negative zero."""
    if text is None or text == "" or text == "null":
        return None
    negative = text.startswith("-")
    body = text[1:] if negative else text
    if (len(text) <= 20 or (negative and len(text) == 21)) and all(c == "." or "0" <= c <= "9" for c in body):
        if body.count(".") <= 1:
            unscaled = int(body.replace(".", "") or 0)
            scale = len(body) - body.find(".") - 1 if "." in body else 0
            return Decimal(-unscaled if negative else unscaled).scaleb(-scale)
    if _DECIMAL_TEXT.fullmatch(text) is None:
        raise NumberFormatException(None)
    value = Decimal(text)
    return value.copy_abs() if value == 0 else value


def get_big_decimal(obj: dict, key: str) -> Decimal | None:  # noqa: N802
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        return Decimal(1) if value else Decimal(0)
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):  # DoubleToDecimal over an infinity
            raise NumberFormatException(None)
        return Decimal(_short_real(value, isinstance(value, Float)))
    if isinstance(value, int):
        return Decimal(value)  # BigDecimal.valueOf(longValue), a BigInteger as it is
    if isinstance(value, str):
        return _decimal_of_text(value)
    raise JSONException("Can not cast '" + _class_name(value) + "' to BigDecimal")


def get_boolean(obj: dict, key: str) -> bool | None:  # noqa: N802
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return _int_value(value) == 1
    if isinstance(value, str):
        return None if _blank_word(value) else value.lower() == "true" or value == "1"
    raise JSONException("Can not cast '" + _class_name(value) + "' to Boolean")


def _reader_info(text: str, index: int) -> str:
    """JSONReader.info(): the offset after the character at ``index`` (none when the reader ran
    past the text), its line and column there, the library's version, and the text."""
    offset = index + 1 if index < len(text) else len(text)
    char = text[index] if index < len(text) else "\x1a"  # EOI, as info() prints it
    line = text.count("\n", 0, offset) + 1
    column = offset - (text.rfind("\n", 0, offset) + 1)
    return f"offset {offset}, character {char}, line {line}, column {column}, fastjson-version 2.0.53 {text}"


def get_json_array(obj: dict, key: str) -> list | None:  # noqa: N802
    """JSONObject.getJSONArray: an array as it is, an object as a one-item array, a text that
    does not start with "[" as a one-item array of itself, a "[..." text parsed; anything else
    is null."""
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    if isinstance(value, str):
        if _blank_word(value):
            return None
        if value[0] != "[":
            return [value]
        try:
            return loads(value)
        except (ValueError, IndexError):
            # the array reader stopped at the end of the text (the jar's own report, at its offset)
            raise JSONException(_reader_info(value, len(value))) from None
    return None


def get_json_object(obj: dict, key: str) -> dict | None:  # noqa: N802
    value = obj.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        if _blank_word(value):
            return None
        index = 0
        while index < len(value) and value[index] in " \t\r\n":
            index += 1
        if value.startswith("null"):  # the reader takes the literal and never sees the rest
            return None
        if index < len(value) and value[0] == '"':  # a JSON string: read, and found not to be an object
            raise JSONException(_reader_info(value, 1))
        if index >= len(value) or value[index] != "{":
            raise JSONException(_reader_info(value, index))  # the object reader at what is not a {
        try:
            return loads(value)
        except (ValueError, IndexError):
            raise JSONException(_reader_info(value, len(value))) from None
    if isinstance(value, dict):
        if not isinstance(value, JSONObject):
            value = JSONObject(value)
            obj[key] = value
        return value
    if isinstance(value, JavaBean):
        return loads(dumps(value, class_names=False))
    return None


def parse_array(text: str | None, element: str | type) -> list | None:
    """JSON.parseArray(text, Class): null for a null or empty text, else the array with every
    item read as the element class."""
    if text is None or text == "":
        return None
    name = element if isinstance(element, str) else element.__java_name__
    return loads(text, f"List<{name}>")
