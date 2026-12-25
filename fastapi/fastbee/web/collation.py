"""java.text.Collator.getInstance(Locale.CHINA): the JDK's zh_CN RuleBasedCollator.

What each character collates to is data the JDK's own rule tables give: its collation elements,
one (primary, secondary, tertiary) order for most Latin and Han characters, the lead 0x7fff and
the code point for a character with an implicit weight (a supplementary character: the lead and
its two surrogates).  ``tools/gen_collation_data.py`` reads the table from the JDK through
``tests/oracle/CollationOracle.java`` into ``collation_data.json``.

``compare`` runs RuleBasedCollator.compare at TERTIARY strength (the zh_CN default) the way the
JDK 8 source does: both element streams together, a primary difference deciding at once, a
secondary or tertiary difference remembered until a stronger one or the end of either string.

Not reproduced: the kana voiced sound marks U+3099 and U+309A have no collation element of their
own, and the JDK's CollationElementIterator contracts them with a preceding kana (か + U+3099
collates as が) and drops the rest of a string in some positions around them; the port's stream is
the concatenation of each character's elements, which matches the JDK for every other character
(``tests/test_collation_oracle.py``).
"""

from __future__ import annotations

import base64
import json
import struct
import zlib
from pathlib import Path

_DATA = Path(__file__).with_name("collation_data.json")
_IMPLICIT_LEAD = 0x7FFF

_table: tuple[tuple[int, ...], dict[int, tuple[tuple[int, int, int], ...]]] | None = None
_elements: dict[str, tuple[tuple[int, int, int], ...]] = {}


def _load() -> tuple[tuple[int, ...], dict[int, tuple[tuple[int, int, int], ...]]]:
    global _table
    if _table is None:
        data = json.loads(_DATA.read_text(encoding="utf-8"))
        if (data["strength"], data["decomposition"]) != (2, 0):  # TERTIARY, NO_DECOMPOSITION
            raise ValueError("collation_data.json is not the zh_CN collator at TERTIARY strength")
        primary = struct.unpack(">65536H", zlib.decompress(base64.b64decode(data["primary"])))
        special = {}
        for code, text in data["special"].items():
            values = [
                (int(text[i : i + 4], 16), int(text[i + 4 : i + 6], 16), int(text[i + 6 : i + 8], 16))
                for i in range(0, len(text), 8)
            ]
            special[int(code, 16)] = tuple(values)
        _table = (primary, special)
    return _table


def elements(char: str) -> tuple[tuple[int, int, int], ...]:
    """The collation elements of one character."""
    cached = _elements.get(char)
    if cached is not None:
        return cached
    primary, special = _load()
    code = ord(char)
    if code > 0xFFFF:
        value = code - 0x10000
        out = ((_IMPLICIT_LEAD, 0, 0), (0xD800 + (value >> 10), 0, 0), (0xDC00 + (value & 0x3FF), 0, 0))
    elif primary[code] == 0xFFFE:
        out = ((_IMPLICIT_LEAD, 0, 0), (code, 0, 0))
    elif primary[code] != 0xFFFF:
        out = ((primary[code], 0, 0),)
    elif code in special:
        out = special[code]
    else:  # a lone surrogate: an implicit weight of its own
        out = ((_IMPLICIT_LEAD, 0, 0), (code, 0, 0))
    _elements[char] = out
    return out


def _stream(text: str) -> list[int]:
    out: list[int] = []
    for char in text:
        for p, s, t in elements(char):
            out.append((p << 16) | (s << 8) | t)
    return out


def compare(source: str | None, target: str | None) -> int:
    """Collator.compare(source, target): -1, 0 or 1; a null argument is the NullPointerException
    the collator's own null check throws."""
    if source is None or target is None:
        from fastbee.web.errors import NullPointerException  # noqa: PLC0415

        raise NullPointerException()
    a, b = _stream(source), _stream(target)
    i = j = 0
    result = 0
    check_sec_ter = True
    check_tertiary = True
    gets = gett = True
    s_order = t_order = 0
    while True:
        if gets:
            s_order = a[i] if i < len(a) else -1
            i += 1
        else:
            gets = True
        if gett:
            t_order = b[j] if j < len(b) else -1
            j += 1
        else:
            gett = True
        if s_order == -1 or t_order == -1:
            break
        p_s, p_t = s_order >> 16, t_order >> 16
        if s_order == t_order:
            continue
        if p_s != p_t:
            if s_order == 0:  # the source element is ignorable: skip it, not the target's
                gett = False
                continue
            if t_order == 0:
                gets = False
                continue
            if p_s == 0:  # a primary-ignorable element against a base character
                if check_sec_ter:
                    result = 1
                    check_sec_ter = False
                gett = False
            elif p_t == 0:
                if check_sec_ter:
                    result = -1
                    check_sec_ter = False
                gets = False
            else:
                return -1 if p_s < p_t else 1
        elif check_sec_ter:  # same primary: secondary, then tertiary
            sec_s, sec_t = (s_order >> 8) & 0xFF, (t_order >> 8) & 0xFF
            if sec_s != sec_t:
                result = -1 if sec_s < sec_t else 1
                check_sec_ter = False
            elif check_tertiary:
                ter_s, ter_t = s_order & 0xFF, t_order & 0xFF
                if ter_s != ter_t:
                    result = -1 if ter_s < ter_t else 1
                    check_tertiary = False
    if s_order != -1:  # the target ran out first: what is left of the source
        while True:
            if s_order >> 16 != 0:
                return 1
            if (s_order >> 8) & 0xFF != 0 and check_sec_ter:
                result = 1
                check_sec_ter = False
            s_order = a[i] if i < len(a) else -1
            i += 1
            if s_order == -1:
                break
    elif t_order != -1:
        while True:
            if t_order >> 16 != 0:
                return -1
            if (t_order >> 8) & 0xFF != 0 and check_sec_ter:
                result = -1
                check_sec_ter = False
            t_order = b[j] if j < len(b) else -1
            j += 1
            if t_order == -1:
                break
    return result
