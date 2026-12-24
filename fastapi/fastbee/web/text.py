"""Java string methods the ported code relies on, with Java's edge rules."""

from __future__ import annotations

import math
import re
import unicodedata

_CONTROL_WHITESPACE = "\t\n\x0b\f\r\x1c\x1d\x1e\x1f"


def java_trim(text: str) -> str:
    """String.trim(): every leading and trailing code unit up to U+0020, and nothing else."""
    return text.strip("".join(chr(code) for code in range(0x21)))


def java_is_whitespace(char: str) -> bool:
    """Character.isWhitespace: a space separator that is not non-breaking, a line or paragraph
    separator, or one of the control whitespace characters (U+001C..U+001F included)."""
    category = unicodedata.category(char)
    if category == "Zs":
        return char not in ("\u00a0", "\u2007", "\u202f")
    return category in ("Zl", "Zp") or char in _CONTROL_WHITESPACE


def java_matches(pattern: str, text: str, flags: int = 0) -> bool:
    """String.matches / Pattern.matches: the whole string, and \\d, \\w, \\s are ASCII as in a Java
    Pattern without UNICODE_CHARACTER_CLASS."""
    return re.fullmatch(pattern, text, flags | re.ASCII) is not None


def java_parse_int(text: str, radix: int = 10) -> int:
    """Integer.parseInt(text, radix), JDK 8 rules: an optional sign, digits via Character.digit
    (any Unicode decimal digit below the radix counts, so "１２" parses), int-range overflow and
    non-digits raise NumberFormatException with the `For input string: "..."` text. HTMLFilter's
    entities and EscapeUtil's %xx units parse through it."""
    return _java_parse(text, radix, -2147483648)


def java_parse_long(text: str, radix: int = 10) -> int:
    """Long.parseLong(text, radix) on the same rules, over the long range."""
    return _java_parse(text, radix, -(2**63))


def _java_parse(text: str, radix: int, minimum: int) -> int:
    from fastbee.web.errors import JavaError

    def fail() -> JavaError:
        return JavaError(f'For input string: "{text}"', "java.lang.NumberFormatException")

    if not text:
        raise fail()
    negative = False
    limit = minimum + 1  # the JDK accumulates negatively, so no intermediate overflows
    index = 0
    first = text[0]
    if first < "0":  # possible leading + or -
        if first == "-":
            negative, limit = True, minimum
        elif first != "+":
            raise fail()
        if len(text) == 1:
            raise fail()
        index = 1
    multmin = -(-limit // radix)  # Java int division truncates toward zero
    result = 0
    while index < len(text):
        digit = _java_digit(text[index], radix)
        index += 1
        if digit < 0 or result < multmin:
            raise fail()
        result *= radix
        if result < limit + digit:
            raise fail()
        result -= digit
    return result if negative else -result


def _java_digit(ch: str, radix: int) -> int:
    """Character.digit(ch, radix): ASCII digits, ASCII letters when the radix is large enough,
    and any Unicode decimal digit (Nd) below the radix; -1 otherwise."""
    if ch in "0123456789":
        value = ord(ch) - ord("0")
    elif "a" <= ch <= "z":
        value = ord(ch) - ord("a") + 10
    elif "A" <= ch <= "Z":
        value = ord(ch) - ord("A") + 10
    else:
        value = unicodedata.decimal(ch, -1)
    return value if 0 <= value < radix else -1


_DECIMAL_DOUBLE = re.compile(r"([+-]?)(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|NaN|Infinity)")
_HEX_DOUBLE = re.compile(r"([+-]?)0[xX](?:[0-9a-fA-F]+(?:\.[0-9a-fA-F]*)?|\.[0-9a-fA-F]+)[pP][+-]?[0-9]+")


def java_parse_double(text: str) -> float:
    """Double.parseDouble(text), JDK 8 rules: String.trim first (chars up to U+0020), then a
    signed NaN, Infinity, decimal or hexadecimal float with an optional d/D/f/F at the end; a
    value out of range is an infinity or a zero, anything else a NumberFormatException carrying
    the trimmed text."""
    from fastbee.web.errors import JavaError

    def fail() -> JavaError:
        return JavaError(f'For input string: "{value}"', "java.lang.NumberFormatException")

    value = java_trim(text)
    body = value[:-1] if value.endswith(("d", "D", "f", "F")) else value
    if _HEX_DOUBLE.fullmatch(body) is None and _DECIMAL_DOUBLE.fullmatch(body) is None:
        # FloatingDecimal reads left to right: a second point is reported before a bad character
        # further on, and a bad character before a second point further on
        point = exponent = False
        for index, char in enumerate(body):
            if "0" <= char <= "9":
                continue
            if char == ".":
                if point:
                    raise JavaError("multiple points", "java.lang.NumberFormatException")
                point = True
            elif char in "eE" and not exponent:
                exponent = True
            elif char in "+-" and (index == 0 or body[index - 1] in "eE"):
                continue
            else:
                raise fail()
        raise fail()
    sign = -1.0 if body.startswith("-") else 1.0
    if body[0] in "+-":
        body = body[1:]
    if body == "NaN":
        return math.nan
    if body == "Infinity":
        return sign * math.inf
    if "x" in body:
        return sign * float.fromhex(body)
    return sign * float(body)


def simple_match(pattern: str | None, text: str | None) -> bool:
    """Spring's PatternMatchUtils.simpleMatch: '*' matches any run of characters."""
    if pattern is None or text is None:
        return False
    first = pattern.find("*")
    if first == -1:
        return pattern == text
    if first == 0:
        if len(pattern) == 1:
            return True
        next_star = pattern.find("*", 1)
        if next_star == -1:
            return text.endswith(pattern[1:])
        part = pattern[1:next_star]
        if not part:
            return simple_match(pattern[next_star:], text)
        found = text.find(part)
        while found != -1:
            if simple_match(pattern[next_star:], text[found + len(part) :]):
                return True
            found = text.find(part, found + 1)
        return False
    if len(text) >= first and text.startswith(pattern[:first]):
        return simple_match(pattern[first:], text[first:])
    return False


def java_split(text: str, separator: str) -> list[str]:
    """String.split with a literal separator: trailing empty strings are dropped, so "-".split("-")
    is []; a text the separator is not in is the one element, so "".split("=") is [""] (JDK 8,
    tests/test_java_split.py)."""
    if separator not in text:
        return [text]
    parts = text.split(separator)
    while parts and parts[-1] == "":
        parts.pop()
    return parts


def java_str(value) -> str:
    """String.valueOf(Object) where StringBuilder.append is used: null reads "null", a boolean "true"."""
    if value is None:
        return "null"
    return ("true" if value else "false") if isinstance(value, bool) else str(value)


def java_substring(text: str, start: int, end: int | None = None) -> str:
    """String.substring(start[, end]) with the StringIndexOutOfBoundsException of JDK 8."""
    from fastbee.web.errors import JavaError

    length = len(text)
    if end is None:
        end = length
    if start < 0:
        raise JavaError(f"String index out of range: {start}", "java.lang.StringIndexOutOfBoundsException")
    if end > length:
        raise JavaError(f"String index out of range: {end}", "java.lang.StringIndexOutOfBoundsException")
    if start > end:
        raise JavaError(
            f"begin {start}, end {end}, length {length}", "java.lang.StringIndexOutOfBoundsException"
        )
    return text[start:end]


def format_placeholder(template: str | None, *params) -> str | None:
    """RuoYi's StringUtils.format, which is Hutool 5.8.20 StrFormatter: each {} takes the next argument.

    A backslash before {} makes it a literal {} and the argument stays for the next placeholder;
    when two backslashes precede {}, one is dropped and the argument is inserted.
    """
    if not params or template is None or not java_trim(template):
        return template
    out: list[str] = []
    handled, index = 0, 0
    while index < len(params):
        delim = template.find("{}", handled)
        if delim == -1:  # no placeholder left: nothing to do, or the rest of the template follows
            return template if handled == 0 else "".join(out) + template[handled:]
        if delim > 0 and template[delim - 1] == "\\":
            out.append(template[handled : delim - 1])
            if delim > 1 and template[delim - 2] == "\\":
                out.append(java_str(params[index]))
                handled = delim + 2
            else:
                out.append("{")
                handled = delim + 1
                index -= 1
        else:
            out.append(template[handled:delim])
            out.append(java_str(params[index]))
            handled = delim + 2
        index += 1
    return "".join(out) + template[handled:]
