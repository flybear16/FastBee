"""org.owasp.html.Encoding: reading character references and writing text back out escaped.

A text is decoded with ``decode_html``; the writer escapes it again by the escaping mode of the
element it sits in (attribute value, PCDATA, RCDATA), through ``encode_*_onto``.
"""

from __future__ import annotations

from fastbee.owasp import _java, html_entities

_HEX = "0123456789abcdef"

# The ASCII characters the writer replaces, and what it writes instead
_REPLACEMENTS: dict[int, str] = {i: "" for i in range(0x20) if i not in (9, 10, 13)}
_REPLACEMENTS.update(
    {
        0x22: "&#34;",  # attribute delimiter
        0x26: "&amp;",  # HTML special
        0x27: "&#39;",  # attribute delimiter
        0x2B: "&#43;",  # UTF-7 special
        0x3C: "&lt;",  # HTML special
        0x3D: "&#61;",  # special in attributes
        0x3E: "&gt;",  # HTML special
        0x40: "&#64;",  # conditional compilation
        0x60: "&#96;",  # attribute delimiter
    }
)
_BANNED_ASCII = frozenset(i for i in range(0x20) if i not in (9, 10, 13))


def _banned(ch: str) -> bool:
    return ord(ch) in _BANNED_ASCII


def longest_prefix_of_good_codeunits(text: str) -> int:
    """The offset of the first banned code unit, or -1."""
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch < "\x20":
            if _banned(ch):
                return i
        elif ch >= "\ud800":
            if ch <= "\udfff":
                if i + 1 < n and _java.is_surrogate_pair(ch, text[i + 1]):
                    i += 1  # the low surrogate is fine too
                else:
                    return i
            elif (ord(ch) & 0xFFFE) == 0xFFFE:
                return i
        i += 1
    return -1


def _strip(builder: list[str], start: int) -> None:
    """In-place on the builder's text: drop the banned control characters, lone surrogates and
    the code points that are not characters."""
    text = "".join(builder)
    tail = text[start:]
    out: list[str] = []
    i, n = 0, len(tail)
    while i < n:
        ch = tail[i]
        if ch < "\x20":
            if _banned(ch):
                i += 1
                continue
        elif ch >= "\ud800":
            if ch <= "\udfff":
                if i + 1 < n and _java.is_surrogate_pair(ch, tail[i + 1]):
                    out.append(ch)
                    out.append(tail[i + 1])
                    i += 1
                i += 1
                continue
            if (ord(ch) & 0xFFFE) == 0xFFFE:
                i += 1
                continue
        out.append(ch)
        i += 1
    builder[:] = [text[:start], "".join(out)]


def strip_banned_codeunits(text: str) -> str:
    safe_limit = longest_prefix_of_good_codeunits(text)
    if safe_limit < 0:
        return text
    builder = [text]
    _strip(builder, safe_limit)
    return "".join(builder)


def decode_html(text: str, in_attribute: bool = False) -> str:
    """Encoding.decodeHtml: every ``&`` that names a character reference is replaced; a banned
    code unit is dropped."""
    first_amp = text.find("&")
    safe_limit = longest_prefix_of_good_codeunits(text)
    if first_amp < 0 and safe_limit < 0:
        return text
    n = len(text)
    builder: list[str] = []
    pos, amp = 0, first_amp
    while amp >= 0:
        builder.append(text[pos:amp])
        pos = html_entities.append_decoded_entity(text, amp, n, in_attribute, builder)
        amp = text.find("&", pos)
    builder.append(text[pos:n])
    # the text before the first "&" or banned code unit, whichever comes first, needs no look
    _strip(
        builder, safe_limit if first_amp < 0 else first_amp if safe_limit < 0 else min(first_amp, safe_limit)
    )
    return "".join(builder)


def _append_numeric_entity(codepoint: int, out: list[str]) -> None:
    """Two decimal digits below 100, else the shortest even number of hex digits."""
    out.append("&#")
    if codepoint < 100:
        out.append(str(codepoint))
    else:
        digits = (
            2
            if codepoint < 0x100
            else 3
            if codepoint < 0x1000
            else 4
            if codepoint < 0x10000
            else 5
            if codepoint < 0x100000
            else 6
        )
        out.append("x")
        out.append("".join(_HEX[(codepoint >> (4 * digit)) & 0xF] for digit in range(digits - 1, -1, -1)))
    out.append(";")


def _encode_html_onto(text: str, out: list[str], brace_replacement: str | None) -> None:
    """The body of the three encode functions: the HTML specials as references, the controls
    elided, a lone surrogate dropped and a supplementary character as a numeric reference."""
    n = len(text)
    pos = 0
    i = 0
    while i < n:
        ch = text[i]
        o = ord(ch)
        if o < 0x80:  # ASCII
            repl = _REPLACEMENTS.get(o)
            if ch == "{" and repl is None:
                if i + 1 == n or text[i + 1] == "{":
                    repl = brace_replacement
            if repl is not None:
                out.extend(text[pos:i])
                out.append(repl)
                pos = i + 1
        elif 0x93A <= o <= 0xC4C and (
            o <= 0x94F
            or 0x985 <= o <= 0x994
            or 0x9BE <= o < 0x9CC  # 0x9CC (Bengali AU) is ok
            or 0x9E0 <= o <= 0x9E3
            or 0xC05 <= o <= 0xC14
            or 0xC3E <= o
            and o != 0xC48  # 0xC48 (Telugu AI) is ok
        ):
            # a vowel sign loses a zero-width non-joiner in front of it
            if pos < i:
                if text[i - 1] == "\u200c":
                    out.extend(text[pos : i - 1])
                    pos = i
            elif out and out[-1] == "\u200c":
                out.pop()
        elif o >= 0xD800:
            if o <= 0xDFFF:
                if i + 1 < n and _java.is_surrogate_pair(ch, text[i + 1]):
                    codepoint = 0x10000 + ((o - 0xD800) << 10) + (ord(text[i + 1]) - 0xDC00)
                    out.extend(text[pos:i])
                    _append_numeric_entity(codepoint, out)
                    i += 1
                    pos = i + 1
                else:
                    out.extend(text[pos:i])  # a lone surrogate is dropped
                    pos = i + 1
            elif o >= 0xFE60:
                out.extend(text[pos:i])
                pos = i + 1
                if (o & 0xFFFE) != 0xFFFE:
                    _append_numeric_entity(o, out)
        elif ch == "\u1fef":  # normalizes to a backtick
            out.extend(text[pos:i])
            out.append("&#8175;")
            pos = i + 1
        i += 1
    out.extend(text[pos:n])


def encode_html_attrib_onto(plain_text: str, out: list[str]) -> None:
    _encode_html_onto(plain_text, out, "{\u200b")


def encode_pcdata_onto(plain_text: str, out: list[str]) -> None:
    _encode_html_onto(plain_text, out, "{<!-- -->")


def encode_rcdata_onto(plain_text: str, out: list[str]) -> None:
    _encode_html_onto(plain_text, out, "{\u200b")
