"""What the sanitizer's Java sources leave to the JVM: UTF-16 text and java.lang.Character."""

from __future__ import annotations

from array import array

MAX_CODE_POINT = 0x10FFFF
_SPACE_CATEGORIES = frozenset({"Zs", "Zl", "Zp"})
_NOT_BREAKING = frozenset({"\u00a0", "\u2007", "\u202f"})
_WHITESPACE_CONTROLS = frozenset("\t\n\x0b\f\r\x1c\x1d\x1e\x1f")


def utf16(text: str) -> str:
    """The text as Java sees it: one Python character per UTF-16 code unit."""
    return "".join(map(chr, array("H", text.encode("utf-16-le", "surrogatepass"))))


def unicode(text16: str) -> str:
    """Back to Python text: a surrogate pair is one character again, a lone surrogate stays one."""
    raw = text16.encode("utf-16-le", "surrogatepass")
    try:
        return raw.decode("utf-16-le")
    except UnicodeDecodeError:  # a lone surrogate somewhere
        out: list[str] = []
        units = array("H", raw)
        i, n = 0, len(units)
        while i < n:
            unit = units[i]
            if 0xD800 <= unit <= 0xDBFF and i + 1 < n and 0xDC00 <= units[i + 1] <= 0xDFFF:
                out.append(chr(0x10000 + ((unit - 0xD800) << 10) + (units[i + 1] - 0xDC00)))
                i += 1
            else:
                out.append(chr(unit))
            i += 1
        return "".join(out)


def is_whitespace(ch: str) -> bool:
    """Character.isWhitespace: a space that also breaks words, and the whitespace controls."""
    return ch in _WHITESPACE_CONTROLS or (
        len(ch) == 1 and _category(ch) in _SPACE_CATEGORIES and ch not in _NOT_BREAKING
    )


def is_letter(ch: str) -> bool:
    """Character.isLetter: a letter category."""
    return ch.isalpha()


def is_surrogate_pair(high: str, low: str) -> bool:
    return "\ud800" <= high <= "\udbff" and "\udc00" <= low <= "\udfff"


def append_code_point(builder: list[str], codepoint: int) -> None:
    """StringBuilder.appendCodePoint: a pair above the BMP, the character itself otherwise."""
    if codepoint <= 0xFFFF:
        builder.append(chr(codepoint))
    else:
        shifted = codepoint - 0x10000
        builder.append(chr(0xD800 + (shifted >> 10)))
        builder.append(chr(0xDC00 + (shifted & 0x3FF)))


def signed32(value: int) -> int:
    """An int arithmetic overflow as Java does it: wrap to 32 bits."""
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def _category(ch: str) -> str:
    import unicodedata

    return unicodedata.category(ch)
