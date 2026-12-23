"""Spring's conversion of request text into Java values, as the bundled Spring 5.3.39 does it.

A @PathVariable, a @RequestParam and a bean bound from the request parameters go through
CustomNumberEditor with allowEmpty: whitespace only is null, every whitespace character is
stripped, 0x / 0X / # mean hexadecimal (Long.decode), anything else is Long.valueOf.
Booleans: CustomBooleanEditor for a @RequestParam / @PathVariable, StringToBooleanConverter for a
bean field; both read true/on/yes/1 and false/off/no/0 whatever the case, and make an empty
value null.
Dates go through DateUtils.parseDate (commons-lang3's FastDateParser): the first of FastBee's
patterns that consumes the whole text wins; a field is the run of digits at its place, however
long, missing fields keep their defaults and out-of-range values roll over.  A value that matches
no pattern becomes null without an error.

Every rule here is compared with the jars themselves in tests/test_convert_oracle.py.
"""

from __future__ import annotations

import datetime as dt
import re
import struct
import unicodedata
from decimal import Decimal

from fastbee.web.text import java_is_whitespace

NFE = "java.lang.NumberFormatException"
IAE = "java.lang.IllegalArgumentException"

DATE_PATTERNS = (
    "yyyy-MM-dd",
    "yyyy-MM-dd HH:mm:ss",
    "yyyy-MM-dd HH:mm",
    "yyyy-MM",
    "yyyy/MM/dd",
    "yyyy/MM/dd HH:mm:ss",
    "yyyy/MM/dd HH:mm",
    "yyyy/MM",
    "yyyy.MM.dd",
    "yyyy.MM.dd HH:mm:ss",
    "yyyy.MM.dd HH:mm",
    "yyyy.MM",
)


class ConversionError(Exception):
    """The exception a converter throws, with the class and the message the Java code reports."""

    def __init__(self, java_class: str, message: str | None):
        super().__init__(message)
        self.java_class = java_class
        self.message = message


def _input(text: str) -> ConversionError:
    return ConversionError(NFE, f'For input string: "{text}"')


def hasText(text: str | None) -> bool:
    return text is not None and len(text) > 0 and any(not java_is_whitespace(char) for char in text)


def trimAllWhitespace(text: str) -> str:
    return "".join(char for char in text if not java_is_whitespace(char))


def _java_trim(text: str) -> str:
    return text.strip("".join(chr(code) for code in range(0x21)))


def _wrap(value: int, bits: int) -> int:
    return (value + 2 ** (bits - 1)) % 2**bits - 2 ** (bits - 1)


# ---------------------------------------------------------------- Integer.parseInt / Long.parseLong


def _digit(char: str, radix: int) -> int:
    """Character.digit: any Unicode decimal digit below the radix, or an ASCII letter."""
    if unicodedata.category(char) == "Nd":
        value = unicodedata.decimal(char)
    elif "a" <= char <= "z":
        value = ord(char) - ord("a") + 10
    elif "A" <= char <= "Z":
        value = ord(char) - ord("A") + 10
    else:
        return -1
    return value if value < radix else -1


def parseRadix(text: str, radix: int, bits: int = 64) -> int:
    """Long.parseLong / Integer.parseInt with their exact sign, digit and overflow checks."""
    if not text:
        raise _input(text)
    negative, index = False, 0
    limit = -(2 ** (bits - 1) - 1)
    if text[0] < "0":
        if text[0] == "-":
            negative, limit = True, -(2 ** (bits - 1))
        elif text[0] != "+":
            raise _input(text)
        if len(text) == 1:
            raise _input(text)
        index = 1
    multmin = -(-limit // radix)  # Java divides toward zero
    result = 0
    while index < len(text):
        digit = _digit(text[index], radix)
        index += 1
        if digit < 0 or result < multmin or result * radix < limit + digit:
            raise _input(text)
        result = result * radix - digit
    return result if negative else -result


def parseLong(text: str) -> int:
    return parseRadix(text, 10, 64)


def parseInt(text: str) -> int:
    return parseRadix(text, 10, 32)


# ---------------------------------------------------------------- NumberUtils.parseNumber


def isHexNumber(value: str) -> bool:
    index = 1 if value.startswith("-") else 0
    return value.startswith("0x", index) or value.startswith("0X", index) or value.startswith("#", index)


def _decode(text: str, radix: int, bits: int) -> int:
    """Long.decode / Integer.decode for a value NumberUtils has already recognised as hexadecimal.
    The first parse covers everything but the negative bound; the JDK then retries with the sign."""
    negative, index = text.startswith("-"), 0
    if negative:
        index = 1
    if text.startswith(("0x", "0X"), index):
        index += 2
    elif text.startswith("#", index):
        index += 1
    if text.startswith(("-", "+"), index):
        raise ConversionError(NFE, "Sign character in wrong position")
    body = text[index:]
    try:
        value = parseRadix(body, radix, bits)
        return _wrap(-value, bits) if negative else value
    except ConversionError:
        return parseRadix(("-" + body) if negative else body, radix, bits)


_RANGES = {"Byte": 8, "Short": 16}


def _integer(trimmed: str, base: str) -> int:
    if isHexNumber(trimmed):
        value = _decode(trimmed, 16, 64 if base == "Long" else 32)
        if base in ("Long", "Integer"):
            return value
        bits = _RANGES[base]
        if not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
            raise ConversionError(NFE, f"Value {value} out of range from input {trimmed}")
        return value
    if base == "Long":
        return parseLong(trimmed)
    value = parseInt(trimmed)
    if base == "Integer":
        return value
    bits = _RANGES[base]
    if not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
        raise ConversionError(NFE, f'Value out of range. Value:"{trimmed}" Radix:10')
    return value


_DECIMAL_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z", re.ASCII)
_DOUBLE = re.compile(
    r"[+-]?(?:NaN|Infinity)|(?:[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?[fFdD]?)\Z", re.ASCII
)
_HEX_FLOAT = re.compile(r"[+-]?0[xX][0-9a-fA-F]*(?:\.[0-9a-fA-F]*)?[pP][+-]?[0-9]+[fFdD]?\Z", re.ASCII)


def _bigDecimal(trimmed: str) -> Decimal:
    """new BigDecimal(String): any Unicode decimal digit, a sign, a fraction and an int exponent.
    Everything it rejects gets a bare NumberFormatException, because the JDK wraps its own index
    errors in one; a scale past the int range alone gets a message."""
    if any(not (unicodedata.category(char) == "Nd" or char in "+-.eE") for char in trimmed):
        raise ConversionError(NFE, None)
    digits = "".join(
        str(unicodedata.decimal(char)) if unicodedata.category(char) == "Nd" else char for char in trimmed
    )
    if not _DECIMAL_NUMBER.match(digits):
        raise ConversionError(NFE, None)
    mantissa, _, exponent = digits.lower().partition("e")
    fraction = mantissa.partition(".")[2]
    exp = int(exponent) if exponent else 0
    if not -(2**31) <= exp <= 2**31 - 1:
        raise ConversionError(NFE, None)
    if not -(2**31) <= len(fraction) - exp <= 2**31 - 1:
        raise ConversionError(NFE, "Scale out of range.")
    value = Decimal(digits)
    return value if value != 0 else abs(value)


def _double(trimmed: str) -> float:
    """Double.valueOf, which also reads hexadecimal floating-point literals."""
    if _HEX_FLOAT.match(trimmed):
        return float.fromhex(trimmed.rstrip("fFdD"))
    if not _DOUBLE.match(trimmed):
        if trimmed.count(".") > 1:
            raise ConversionError(NFE, "multiple points")
        raise _input(trimmed)
    return float(trimmed.rstrip("fFdD"))


def float32(value: float) -> float:
    """The double Float.parseFloat returns: the value at float precision, infinite past that range."""
    try:
        return struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError:
        return float("inf") if value > 0 else float("-inf")


def parse_number(text: str | None, java_type: str) -> int | float | Decimal | None:
    """CustomNumberEditor(type, true).setAsText(text) followed by getValue()."""
    return None if not hasText(text) else _parse_number(text, java_type)


def parse_number_cs(text: str, java_type: str) -> int | float | Decimal | None:
    """NumberUtils.parseNumber as StringToNumberConverterFactory calls it: the converter behind an element of an
    array or collection, where only an empty String is null and whitespace alone is a NumberFormatException."""
    return None if text == "" else _parse_number(text, java_type)


def _parse_number(text: str, java_type: str) -> int | float | Decimal:
    trimmed = trimAllWhitespace(text)
    base = java_type.rsplit(".", 1)[-1]
    if base in ("Byte", "Short", "Integer", "Long"):
        return _integer(trimmed, base)
    if base == "BigDecimal":
        return _bigDecimal(trimmed)
    if base == "Double":
        return _double(trimmed)
    if base == "Float":
        return float32(_double(trimmed))
    raise TypeError(f"no number editor for {java_type}")


# ---------------------------------------------------------------- booleans

_TRUE, _FALSE = {"true", "on", "yes", "1"}, {"false", "off", "no", "0"}


def _boolean(value: str, message: str) -> bool:
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConversionError(IAE, message)


def to_bool(text: str | None) -> bool | None:
    """CustomBooleanEditor(true).setAsText, the editor behind a @RequestParam / @PathVariable Boolean."""
    if not hasText(text):
        return None
    return _boolean(_java_trim(text).lower(), f"Invalid boolean value [{text}]")


def to_bool_cs(text: str | None) -> bool | None:
    """StringToBooleanConverter.convert, the converter a bean field goes through."""
    value = _java_trim(text)
    if value == "":
        return None
    return _boolean(value.lower(), f"Invalid boolean value '{text}'")


# ---------------------------------------------------------------- dates

_TOKEN = re.compile(r"([yMdhHmsS])\1*|([^yMdhHmsS]+)")
_DIGITS = r"(\s*)(\d+)"  # a field skips the whitespace before it; \d is any Unicode decimal digit


def parse_date(text: str | None) -> dt.datetime | None:
    if text is None:
        return None
    for pattern in DATE_PATTERNS:
        parsed = _parse_with(pattern, text)
        if parsed is not None:
            return parsed
    return None


def _parse_with(pattern: str, text: str) -> dt.datetime | None:
    regex: list[str] = []
    letters: list[str] = []
    for match in _TOKEN.finditer(pattern):
        if match.group(2) is not None:
            regex.append(re.escape(match.group(2)))
        else:
            regex.append(_DIGITS)
            letters.append(match.group(1))
    found = re.compile("".join(regex) + r"\Z").match(text)
    if found is None:
        return None
    fields = {letter: int(found.groups()[2 * i + 1]) for i, letter in enumerate(letters)}
    year, month = fields.get("y", 1970), fields.get("M", 1) - 1
    year += month // 12
    try:
        base = dt.datetime(year, month % 12 + 1, 1)
        return base + dt.timedelta(
            days=fields.get("d", 1) - 1,
            hours=fields.get("H", 0),
            minutes=fields.get("m", 0),
            seconds=fields.get("s", 0),
        )
    except (ValueError, OverflowError):
        return None  # a year outside 1..9999: the Date Java builds here has no datetime counterpart
