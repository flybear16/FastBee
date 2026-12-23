"""com.fastbee.common.utils.html.EscapeUtil (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/html/EscapeUtil.java).

escape/unescape are the JS-style `%XX` / `%uXXXX` codec (lowercase hex, `%u` from one char upward,
`%u` padded to four digits below 0x1000); clean() is `new HTMLFilter().filter(content)`. Java
notes kept: encode walks charAt units, so a character outside the BMP escapes as its surrogate
pair (😀 becomes %ud83d%ude00) and decode hands back the same two units as two surrogate chars —
the Python strs stay positional with Java's UTF-16 and transport code re-joins them. decode
parses with Integer.parseInt rules (java_parse_int): bad or short hex throws the same
NumberFormatException / StringIndexOutOfBoundsException text, a negative %xx decodes through the
(char) truncation, and fullwidth digits count because Character.digit accepts Unicode decimals.
isEmpty is RuoYi's null-or-trim-empty: encode answers "" for it, decode hands the input back.
"""

from __future__ import annotations

from fastbee.app.common.utils.html.html_filter import HTMLFilter
from fastbee.web.errors import JavaError
from fastbee.web.text import java_parse_int, java_substring, java_trim

RE_HTML_MARK = r"(<[^<]*?>)|(<[\s]*?/[^<]*?>)|(<[^<]*?/[\s]*?>)"


def escape(text: str | None) -> str:
    if text is None or java_trim(text) == "":
        return ""

    tmp: list[str] = []
    for c in _utf16(text):
        if c < 256:
            tmp.append(f"%{c:02x}" if c < 16 else f"%{c:x}")
        else:
            tmp.append(f"%u{c:04x}" if c <= 0xFFF else f"%u{c:x}")
    return "".join(tmp)


def _utf16(text: str):
    """The text as Java charAt sees it: astral code points yield their surrogate pair."""
    for ch in text:
        code = ord(ch)
        if code < 0x10000:
            yield code
        else:
            offset = code - 0x10000
            yield 0xD800 + (offset >> 10)
            yield 0xDC00 + (offset & 0x3FF)


def unescape(content: str | None) -> str | None:
    if content is None or java_trim(content) == "":
        return content

    tmp: list[str] = []
    last_pos = 0
    while last_pos < len(content):
        pos = content.find("%", last_pos)
        if pos == last_pos:
            if pos + 1 >= len(content):
                # content.charAt(pos + 1) throws
                raise JavaError(
                    f"String index out of range: {pos + 1}", "java.lang.StringIndexOutOfBoundsException"
                )
            if content[pos + 1] == "u":
                ch = java_parse_int(java_substring(content, pos + 2, pos + 6), 16)
                tmp.append(chr(ch & 0xFFFF))
                last_pos = pos + 6
            else:
                ch = java_parse_int(java_substring(content, pos + 1, pos + 3), 16)
                tmp.append(chr(ch & 0xFFFF))
                last_pos = pos + 3
        elif pos == -1:
            tmp.append(content[last_pos:])
            last_pos = len(content)
        else:
            tmp.append(content[last_pos:pos])
            last_pos = pos
    return "".join(tmp)


def clean(content: str) -> str:
    return HTMLFilter().filter(content)
