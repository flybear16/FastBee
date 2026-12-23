"""org.owasp.html.HtmlEntities: the character references of HTML5 and how a ``&`` is decoded.

The names and their values are in ``owasp_data.json``; this module is the trie walk of
``appendDecodedEntity``, which also reads the numeric references, with Java's int arithmetic.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from fastbee.owasp import _java

DATA = Path(__file__).resolve().parent / "owasp_data.json"


@functools.cache
def entities() -> dict[str, str]:
    table = json.loads(DATA.read_text("utf-8"))["entities"]
    return {name: _java.utf16(value) for name, value in table.items()}


class _Trie:
    """org.owasp.html.Trie: a node is a decoded value when it ends a name, and a child per next character."""

    __slots__ = ("value", "children")

    def __init__(self):
        self.value: str | None = None
        self.children: dict[str, _Trie] = {}

    def lookup(self, ch: str) -> _Trie | None:
        return self.children.get(ch)


@functools.cache
def trie() -> _Trie:
    root = _Trie()
    for name, value in entities().items():
        node = root
        for ch in name:
            node = node.children.setdefault(ch, _Trie())
        node.value = value
    return root


@functools.cache
def longest_entity_name() -> int:
    return max(len(name) for name in entities())


def _is_id_continue(ch: str) -> bool:
    return "0" <= ch <= "9" or "a" <= chr(ord(ch) | 32) <= "z" or ch == "-"


def _continues_name(ch: str) -> bool:
    return "0" <= ch <= "9" or "a" <= chr(ord(ch) | 32) <= "z" or ch == "="


def _may_complete(in_attribute: bool, html: str, i: int, limit: int) -> bool:
    if in_attribute and html[i] != ";" and i + 1 < limit and _continues_name(html[i + 1]):
        return False
    return True


def append_decoded_entity(html: str, offset: int, limit: int, in_attribute: bool, out: list[str]) -> int:
    """Decode the reference that starts at ``offset`` into ``out``; the offset after it."""
    if html[offset] != "&":
        out.append(html[offset])
        return offset + 1
    if offset + 2 >= limit:
        out.append("&")
        return offset + 1
    limit = min(limit, offset + 1 + longest_entity_name())
    ch1, ch2 = html[offset + 1], html[offset + 2]
    codepoint = -1
    tail = limit
    if ch1 == "#":
        if ch2 == "x" or ch2 == "X":
            if limit == offset + 3:  # no digits
                out.append("&")
                return offset + 1
            codepoint, i = 0, offset + 3
            while i < limit:
                digit = html[i]
                if not _is_id_continue(digit):
                    if i == offset + 3:
                        codepoint = -1
                    if digit == ";":
                        i += 1
                    tail = i
                    break
                if "0" <= digit <= "9":
                    codepoint = _java.signed32((codepoint << 4) | (ord(digit) & 0xF))
                elif "a" <= digit.lower() <= "f":  # A-F and a-f: digit & 7 is 1..6
                    codepoint = _java.signed32((codepoint << 4) | ((ord(digit) & 0x7) + 9))
                else:
                    codepoint = -1
                    break
                i += 1
        else:
            codepoint, i = 0, offset + 2
            while i < limit:
                digit = html[i]
                if not _is_id_continue(digit):
                    if i == offset + 2:
                        codepoint = -1
                    if digit == ";":
                        i += 1
                    tail = i
                    break
                if "0" <= digit <= "9":
                    codepoint = _java.signed32(codepoint * 10 + ord(digit) - 48)
                else:
                    codepoint = -1
                    break
                i += 1
        if codepoint > _java.MAX_CODE_POINT:
            codepoint = 0xFFFD  # unknown
    else:
        named = None
        node = trie()
        for i in range(offset + 1, limit):
            node = node.lookup(html[i])
            if node is None:
                break
            if node.value is not None and _may_complete(in_attribute, html, i, limit):
                named, tail = node, i + 1
        if named is None:  # HTML4 names are not case sensitive
            node = trie()
            for i in range(offset + 1, limit):
                name_char = html[i]
                if "A" <= name_char <= "Z":
                    name_char = chr(ord(name_char) | 32)
                node = node.lookup(name_char)
                if node is None:
                    break
                if node.value is not None and _may_complete(in_attribute, html, i, limit):
                    named, tail = node, i + 1
        if named is not None:
            out.append(named.value)
            return tail
    if codepoint < 0:
        out.append("&")
        return offset + 1
    _java.append_code_point(out, codepoint)
    return tail
