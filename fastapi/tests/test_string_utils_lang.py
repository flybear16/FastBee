"""The three commons-lang3 3.12.0 members the upload and download endpoints call, against the
compiled jar (tests/oracle/StringUtilsOracle.java): both are fed the same arguments and must
answer the same string, or the same null."""

from __future__ import annotations

import base64
import itertools

import pytest

from fastbee.app.common.utils import string_utils
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

TEXTS = [None, "", "abc", "abcba", "a", "abcabc", "/profile/upload/2026/12/20/a.png", "a\u0001b"]
SEPARATORS = [None, "", "a", "b", "z", "ab", "/", "a\u0001"]
ITEMS = [None, "", "a", "b", "中文"]
JOINS = [(None, ","), ([], ","), ([], None)]
JOINS += [(list(items), sep) for items in itertools.product(ITEMS, repeat=2) for sep in (None, "", ",")]
JOINS += [((None, None, "x"), ","), (["a", None, "b"], ","), (["a"], None), ([None], ",")]


def encode(value: str | None) -> str:
    return "-" if value is None else base64.b64encode(value.encode()).decode()


def decode(text: str) -> str | None:
    return None if text == "null" else base64.b64decode(text).decode()


def oracle(lines: list[str]) -> list:
    return [
        decode(line) for line in jdk_oracle.run("StringUtilsOracle", "\n".join(lines) + "\n").splitlines()
    ]


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("separator", SEPARATORS)
def test_substring_after_and_after_last_agree_with_the_jar(text, separator):
    first = encode(text)
    expected = oracle([f"after\t{first}\t{encode(separator)}", f"afterLast\t{first}\t{encode(separator)}"])
    assert string_utils.substringAfter(text, separator) == expected[0]
    assert string_utils.substringAfterLast(text, separator) == expected[1]


def test_join_agrees_with_the_jar():
    lines = [
        "\t".join(
            [
                "join",
                "-"
                if items is None
                else encode("\u0001".join("\u0000" if item is None else item for item in items)),
                encode(separator),
            ]
        )
        for items, separator in JOINS
    ]
    assert [string_utils.join(items, separator) for items, separator in JOINS] == oracle(lines)


def test_join_writes_the_java_text_of_numbers_and_booleans():
    assert string_utils.join([1, True, None, 2.5], ",") == "1,true,,2.5"
    assert string_utils.join([None], ",") == ""  # alone: Objects.toString(null, "")
    assert string_utils.join("ab", "-") == "a-b"
