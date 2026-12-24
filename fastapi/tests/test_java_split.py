"""java_split is JDK 8's String.split for a literal separator.  The expectations are what the JDK
answered for these inputs (javac/java 1.8.0_504), among them the rule that matters for an Excel
cell's readConverterExp: a text the separator is not in is the one element, "" included, where
the trailing-empty rule alone would answer []."""

import pytest

from fastbee.web.text import java_split


@pytest.mark.parametrize(
    ("text", "separator", "expected"),
    [
        ("", "=", [""]),
        ("abc", "=", ["abc"]),
        ("a=", "=", ["a"]),
        ("=a", "=", ["", "a"]),
        ("=", "=", []),
        ("-a-b", "-", ["", "a", "b"]),
        ("a--b--", "--", ["a", "b"]),
        ("a,b,,", ",", ["a", "b"]),
        (",,", ",", []),
    ],
)
def test_java_split(text: str, separator: str, expected: list[str]) -> None:
    assert java_split(text, separator) == expected
