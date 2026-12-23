"""cn.hutool.core.convert.Convert, the getters ExcelUtil and the services use (hutool-all 5.8.20, the
Hutool jar the Java backend loads first).

``toStr`` is ``AbstractConverter.convertToStr`` followed by ``StringConverter``: null stays null, a
CharSequence is itself, anything else is its ``toString()``.  The numbers are
``NumberConverter.convert``: the value's text loses its blank characters and a trailing D, L or F,
then goes through ``NumberUtil``: ``Long.parseLong`` and the like and, where those fail,
``NumberUtil.parseNumber``, which is the default locale's ``DecimalFormat`` reading the longest
numeric prefix and answering a BigDecimal.  A single value is converted quietly: where the
converter throws, the answer is the default.  The array getters let the exception out.

The rules here are compared with the jar itself in tests/test_hutool_convert_oracle.py.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastbee.web.convert import ConversionError, _bigDecimal, _digit, _double, float32, parseRadix
from fastbee.web.convert import parseInt as _parseInt
from fastbee.web.convert import parseLong as _parseLong
from fastbee.web.errors import JavaError
from fastbee.web.jdtoa import java_double
from fastbee.web.text import java_str, java_trim

NFE = "java.lang.NumberFormatException"
ARITHMETIC = "java.lang.ArithmeticException"

# CharUtil.isBlankChar: a whitespace or space character, or one of these
_BLANK_CHARS = frozenset("\ufeff\u202a\0\u3164\u2800\u180e")
_TRUE_WORDS = frozenset(("true", "yes", "y", "t", "ok", "1", "on", "是", "对", "真", "對", "√"))


def _blank(char: str) -> bool:
    return "\x1c" <= char <= "\x1f" or char in _BLANK_CHARS or char.isspace()


def _is_blank(text: str | None) -> bool:
    """StrUtil.isBlank: null, empty, or blank characters only."""
    return text is None or all(_blank(char) for char in text)


def _trim(text: str | None) -> str | None:
    """StrUtil.trim: the blank characters off both ends."""
    if text is None:
        return None
    start, end = 0, len(text)
    while start < end and _blank(text[start]):
        start += 1
    while end > start and _blank(text[end - 1]):
        end -= 1
    return text[start:end]


def to_str(value: Any, default: str | None = None) -> str | None:
    """Convert.toStr(value), or toStr(value, defaultValue): a null value answers the default."""
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return java_double(value)
    if isinstance(value, Decimal):
        return str(value)  # BigDecimal.toString()
    if isinstance(value, datetime):
        # java.sql.Timestamp.toString(): the fraction keeps one digit at least
        micros = f"{value.microsecond:06d}".rstrip("0") or "0"
        return value.strftime("%Y-%m-%d %H:%M:%S.") + micros
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    return str(value)


# ---------------------------------------------------------------- the JDK's number parsing


def _int32(value: int) -> int:
    return (value + 2**31) % 2**32 - 2**31


def _wrap(value: int, bits: int) -> int:
    return (value + 2 ** (bits - 1)) % 2**bits - 2 ** (bits - 1)


def _parse_long(text: str, radix: int = 10) -> int:
    """Long.parseLong(text, radix), its exception included."""
    try:
        return parseRadix(text, radix, 64)
    except ConversionError as error:
        raise JavaError(error.message, NFE) from None


def _parse_int(text: str, radix: int = 10) -> int:
    """Integer.parseInt(text, radix), its exception included."""
    try:
        return parseRadix(text, radix, 32)
    except ConversionError as error:
        raise JavaError(error.message, NFE) from None


class _Digits:
    """java.text.DigitList as subparse fills it: the significant digits and where the decimal point is."""

    def __init__(self) -> None:
        self.digits: list[str] = []
        self.decimal_at = 0

    def fits_into_long(self, positive: bool) -> bool:
        """fitsIntoLong(positive, true): trailing zeros trimmed, 19 digits at most, and
        9223372036854775808 only as a negative (Long.MIN_VALUE)."""
        digits = "".join(self.digits).rstrip("0")
        count = len(digits)
        if count == 0:
            return True
        if self.decimal_at < count or self.decimal_at > 19:
            return False
        if self.decimal_at < 19:
            return True
        for mine, limit in zip(digits, "9223372036854775808"):
            if mine > limit:
                return False
            if mine < limit:
                return True
        return not positive

    def long_value(self) -> int:
        """getLong(): the digits as a long; 9223372036854775808 is Long.MIN_VALUE."""
        if not self.digits:
            return 0
        text = "".join(self.digits)
        return -(2**63) if text == "9223372036854775808" else _parse_long(text)

    def big_decimal(self) -> Decimal:
        """getBigDecimal(), with the scale check BigDecimal applies: it is an int."""
        count = len(self.digits)
        shift = _int32(self.decimal_at - count)  # Java's int arithmetic, overflow included
        if -shift > 2**31 - 1:  # BigDecimal.checkedScale
            raise JavaError("Underflow", ARITHMETIC)
        return Decimal((0, tuple(int(digit) for digit in self.digits), shift))


class _Unparseable(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


_NAN, _INFINITY = "\ufffd", "\u221e"  # DecimalFormatSymbols of zh_CN


def _subparse(text: str, position: int, exponent: bool) -> tuple[bool, int, bool, _Digits] | None:
    """DecimalFormat.subparse on JDK 8 with the prefixes "" and "-": (positive, the next position,
    infinite, the digits), or None where it fails."""
    positive = not text.startswith("-", position)
    if not positive:
        position += 1
    if not exponent and text.startswith(_INFINITY, position):
        return positive, position + 1, True, _Digits()

    digits, digit_count, backup = _Digits(), 0, -1
    saw_decimal = saw_exponent = saw_digit = False
    exponent_value = 0
    while position < len(text):
        char = text[position]
        digit = _digit(char, 10)
        if digit == 0:
            backup = -1  # a leading zero is not stored before the decimal point
            saw_digit = True
            if not digits.digits:
                if not saw_decimal:
                    position += 1
                    continue
                digits.decimal_at -= 1
            else:
                digit_count += 1
                digits.digits.append("0")
        elif digit > 0:
            saw_digit = True
            digit_count += 1
            digits.digits.append(chr(digit + 48))
            backup = -1
        elif not exponent and char == ".":
            if saw_decimal:
                break
            digits.decimal_at = digit_count
            saw_decimal = True
        elif not exponent and char == ",":  # kept only where a digit follows it
            if saw_decimal:
                break
            backup = position
        elif not exponent and text.startswith("E", position) and not saw_exponent:
            tail = _subparse(text, position + 1, True)
            if tail and tail[3].fits_into_long(tail[0]):
                position = tail[1]
                exponent_value = _int32(tail[3].long_value())
                if not tail[0]:
                    exponent_value = _int32(-exponent_value)
                saw_exponent = True
            break  # taken or not, the exponent ends the number
        else:
            break
        position += 1
    if backup != -1:
        position = backup
    if not saw_decimal:
        digits.decimal_at = digit_count
    digits.decimal_at = _int32(digits.decimal_at + exponent_value)
    if not saw_digit and digit_count == 0:
        return None
    return positive, position, False, digits


def _format_parse(text: str) -> Decimal | float:
    """NumberFormat.getInstance().parse(text) in zh_CN with parseBigDecimal on: a BigDecimal, or a
    Double for the NaN and infinity symbols.  _Unparseable is the exception NumberFormat throws."""
    if text.startswith(_NAN):
        return float("nan")
    parsed = _subparse(text, 0, False)
    if parsed is None or parsed[1] == 0:
        raise _Unparseable(f'Unparseable number: "{text}"')
    positive, _, infinite, digits = parsed
    if infinite:
        return float("inf") if positive else float("-inf")
    value = digits.big_decimal()
    return value.copy_negate() if not positive and value else value  # BigDecimal has no negative zero


def _parse_number(text: str) -> int | Decimal | float:
    """NumberUtil.parseNumber: a Long for 0x text, else what the number format reads."""
    if text[:2].lower() == "0x":
        return _parse_long(text[2:], 16)
    if text.startswith("+"):
        text = text[1:]
    try:
        return _format_parse(text)
    except _Unparseable as error:
        raise JavaError(error.message, NFE) from None


def _big_decimal(text: str) -> Decimal:
    """new BigDecimal(text), its exception included."""
    try:
        return _bigDecimal(text)
    except ConversionError as error:
        raise JavaError(error.message, NFE) from None


# ---------------------------------------------------------------- Number.longValue() and the rest


def _narrow(number: Decimal, bits: int) -> int:
    """A BigDecimal cast to an int or a long: truncated toward zero, its low ``bits`` bits kept.
    A value c x 10^exp with exp >= bits is divisible by 2^bits, so its low bits are zero without
    building the number, which for a large exp would not fit in memory."""
    if number.as_tuple().exponent >= bits:
        return 0
    return _wrap(int(number.to_integral_value(rounding="ROUND_DOWN")), bits)


def _long_value(number: Any) -> int | None:
    """Number.longValue(): an integer as it is, a decimal truncated toward zero and wrapped to 64
    bits, a double truncated and clamped to the long's range."""
    if isinstance(number, bool):
        return int(number)
    if isinstance(number, int):
        return number
    if isinstance(number, Decimal):
        return _narrow(number, 64)
    if number != number:
        return 0
    if number >= 2**63:
        return 2**63 - 1
    if number <= -(2**63):
        return -(2**63)
    return int(number)


def _int_value(number: Any) -> int | None:
    """Number.intValue(): the long's low 32 bits, a double clamped to the int's range."""
    if isinstance(number, bool):
        return int(number)
    if isinstance(number, int):
        return _wrap(number, 32)
    if isinstance(number, Decimal):
        return _narrow(number, 32)
    if number != number:
        return 0
    if number >= 2**31:
        return 2**31 - 1
    if number <= -(2**31):
        return -(2**31)
    return int(number)


def _double_value(number: Any) -> float | None:
    """Number.doubleValue(): a BigDecimal through its text, as Double.parseDouble reads it."""
    if number is None:
        return None
    if isinstance(number, bool):
        return 1.0 if number else 0.0
    if isinstance(number, Decimal):
        return float(str(number))  # infinite past the double's range, as in Java
    return float(number)


def _float_value(number: Any) -> float | None:
    """Number.floatValue(): the double at float precision, infinite past the float's range."""
    wide = _double_value(number)
    if wide is None:
        return None
    if wide != wide:
        return wide
    try:
        return float32(wide)
    except OverflowError:
        return float("inf") if wide > 0 else float("-inf")


def _epoch_millis(value: datetime) -> int:
    """Date.getTime() for a datetime read in the zone the port reads dates in."""
    from fastbee.app.common.utils.date_utils import ZONE

    return int(value.replace(tzinfo=ZONE).timestamp() * 1000)


# ---------------------------------------------------------------- NumberUtil.parseInt and its kin


def _parse_long_text(text: str) -> int:
    """NumberUtil.parseLong(String)."""
    if _is_blank(text):
        return 0
    if text.startswith("0x"):
        return _parse_long(text[2:], 16)
    try:
        return _parseLong(text)
    except ConversionError:
        return _long_value(_parse_number(text))


def _parse_int_text(text: str) -> int:
    """NumberUtil.parseInt(String)."""
    if _is_blank(text):
        return 0
    if "e" in text.lower():
        raise JavaError(f"Unsupported int format: [{text}]", NFE)
    if text[:2].lower() == "0x":
        return _parse_int(text[2:], 16)
    try:
        return _parseInt(text)
    except ConversionError:
        return _int_value(_parse_number(text))


def _parse_double_text(text: str) -> float:
    """NumberUtil.parseDouble(String)."""
    if _is_blank(text):
        return 0.0
    try:
        return _double(text)
    except ConversionError:
        return _double_value(_parse_number(text))


def _parse_float_text(text: str) -> float:
    """NumberUtil.parseFloat(String)."""
    if _is_blank(text):
        return 0.0
    try:
        return float32(_double(text))
    except (ConversionError, OverflowError):
        return _float_value(_parse_number(text))


def _big_decimal_text(text: str) -> Decimal | None:
    """NumberUtil.toBigDecimal(String): blank text is zero."""
    if _is_blank(text):
        return Decimal(0)
    try:
        number = _parse_number(text)
        return number if isinstance(number, Decimal) else _big_decimal(str(number))
    except JavaError:
        return _big_decimal(text)


# ---------------------------------------------------------------- NumberConverter.convert


def _number_text(value: Any) -> str | None:
    """NumberConverter.convertToStr: the text trimmed, without a trailing D, L or F type suffix."""
    text = _trim(to_str(value))
    if text is not None and len(text) > 1 and text[-1].upper() in ("D", "L", "F"):
        text = text[:-1]
    return text


def _number_of(value: Any) -> Any:
    """The value as the Number the converter sees: a Boolean is 1 or 0, a Date its milliseconds."""
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float, Decimal)):
        return value
    if isinstance(value, datetime):
        return _epoch_millis(value)
    return None


_NUMBERS = {
    "Integer": _int_value,
    "Long": _long_value,
    "Double": _double_value,
    "Float": _float_value,
    "BigInteger": _long_value,
}
_TEXTS = {
    "Integer": _parse_int_text,
    "Long": _parse_long_text,
    "Double": _parse_double_text,
    "Float": _parse_float_text,
    "BigDecimal": _big_decimal_text,
}


def _as_big_decimal(number: Any) -> Decimal | None:
    """NumberUtil.toBigDecimal(Number): a BigDecimal as it is, any number through its toString()."""
    if isinstance(number, bool):
        return Decimal(int(number))
    if isinstance(number, Decimal):
        return number
    return _big_decimal(java_double(number) if isinstance(number, float) else str(number))


def _convert_number(value: Any, target: str) -> Any:
    """NumberConverter.convert(value, targetType) for the types the ported code asks for."""
    number = _number_of(value)
    if number is not None:
        if target == "BigDecimal":
            return _as_big_decimal(number)
        return _NUMBERS[target](number)
    text = _number_text(value)
    if target == "BigDecimal":  # its own path: blank text is zero, not null
        return _TEXTS[target](text)
    if _is_blank(text):
        return None
    if target in ("Byte", "Short"):  # Byte.valueOf / Short.valueOf: a decimal int in range
        number = _parse_int(text)
        low, high = (-128, 127) if target == "Byte" else (-32768, 32767)
        if not low <= number <= high:
            raise JavaError(f'Value out of range. Value:"{text}" Radix:10', NFE)
        return number
    if target == "BigInteger":
        return _parse_big_integer_text(text)
    return _TEXTS[target](text)


def _parse_big_integer_text(text: str) -> int | None:
    """NumberUtil.toBigInteger(String): new BigInteger(text), its digits any length."""
    body = text[1:] if text[:1] in "+-" else text
    if not body or not all(_digit(char, 10) >= 0 for char in body):
        raise JavaError(None, NFE)
    return int(text)


def _quietly(value: Any, target: str, default: Any = None) -> Any:
    """convertQuietly: the converter's answer, the default for a null value and where it throws."""
    try:
        result = None if value is None else _convert_number(value, target)
    except Exception:  # noqa: BLE001 - any exception, as the quiet conversion does
        result = None
    return default if result is None else result


def to_int(value: Any, default: int | None = None) -> int | None:
    """Convert.toInt(value), or toInt(value, defaultValue)."""
    return _quietly(value, "Integer", default)


def to_long(value: Any, default: int | None = None) -> int | None:  # noqa: N802
    """Convert.toLong(value), or toLong(value, defaultValue)."""
    return _quietly(value, "Long", default)


def to_double(value: Any, default: float | None = None) -> float | None:  # noqa: N802
    """Convert.toDouble(value), or toDouble(value, defaultValue)."""
    return _quietly(value, "Double", default)


def to_float(value: Any, default: float | None = None) -> float | None:  # noqa: N802
    """Convert.toFloat(value), or toFloat(value, defaultValue)."""
    return _quietly(value, "Float", default)


def to_bigDecimal(value: Any, default: Decimal | None = None) -> Decimal | None:  # noqa: N802
    """Convert.toBigDecimal(value), or toBigDecimal(value, defaultValue)."""
    return _quietly(value, "BigDecimal", default)


def to_bool(value: Any, default: bool | None = None) -> bool | None:
    """Convert.toBool(value), or toBool(value, defaultValue): a number is non-zero; a text is true
    when, trimmed and lower-cased, it is true, yes, y, t, ok, 1, on, 是, 对, 真, 對 or √."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return _double_value(value) != 0
    text = to_str(value)
    return java_trim(text).lower() in _TRUE_WORDS if not _is_blank(text) else False


# ---------------------------------------------------------------- arrays


def to_long_array(value: Any) -> list[int | None] | None:
    """Convert.toLongArray(value): the text split on commas, each element as a Long; a blank element
    is null and an element that does not convert throws NumberFormatException."""
    if value is None:
        return None
    return [_convert_number(item, "Long") for item in java_str(value).split(",")]


def to_str_array(value: Any) -> list[str] | None:
    """Convert.toStrArray(value): the text split on commas; the empty text is one empty element."""
    if value is None:
        return None
    return java_str(value).split(",")
