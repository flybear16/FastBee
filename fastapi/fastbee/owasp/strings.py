"""org.owasp.html.Strings: the few character helpers the sanitizer is written with."""

from __future__ import annotations

HTML_SPACES = frozenset(" \t\n\f\r")


def to_lower(text: str) -> str:
    """Strings.toLowerCase: ASCII letters only."""
    return (
        text.lower() if text.isascii() else "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)
    )


def is_html_space(ch: str) -> bool:
    return ch in HTML_SPACES


def contains_html_space(text: str) -> bool:
    return any(ch in HTML_SPACES for ch in text)


def strip_html_spaces(text: str) -> str:
    return text.strip(" \t\n\f\r")


def region_matches_ignore_case(a: str, aoffset: int, b: str, boffset: int, n: int) -> bool:
    """Strings.regionMatchesIgnoreCase: the ASCII letters without their case."""
    if aoffset + n > len(a) or boffset + n > len(b):
        return False
    for i in range(n):
        c, d = a[aoffset + i], b[boffset + i]
        if c != d and not ("A" <= c <= "z" and c.lower() == d.lower()):
            return False
    return True
