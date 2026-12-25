"""The port of java.text.Collator (Locale.CHINA): fastbee/web/collation.py against the JDK's own
RuleBasedCollator through tests/oracle/CollationOracle.java, and the data table it reads."""

from __future__ import annotations

import random
import subprocess
import sys
from functools import cmp_to_key
from pathlib import Path

import pytest

from fastbee.app.sip.model.base_tree import BaseTree
from fastbee.app.sip.service.impl.sip_device_channel_service_impl import (
    _base_tree_compare_to,
    _collator_compare,
)
from fastbee.web import collation
from fastbee.web.errors import NullPointerException
from tests import jdk_oracle

ROOT = Path(__file__).resolve().parent.parent

HAN = [chr(code) for code in range(0x4E00, 0x9FA6)]
PIECES = [
    "e", "é", "É", "e\u0301", "E\u0301", "\u0301", "æ", "ǆ", "ß", "ẞ", "ﬁ", "ﬂ", "ｱ", "ア", "あ",
    "한", "韩", "ㄅ", "١", "①", "⑴", "℃", "Ⅲ", "ⅲ", "‿", "a\u00adb", "a b", "a\u0301\u0327", "Å",
    "Ǆ", "ǅ", "Ω", "ω", "ⓐ", "Ⓐ", "ｶ", "カ", "ガ", "か", "が", "\u200b", "\u00a0", "北", "京",
    "北门", "东门", "南门", "西门", "摄像机01", "摄像机10", "Camera 01", "camera 02", "IPdome",
    "𠀀", "𠀁", "𠀀a", "", "0", "9", "-", "_", "～", "·", "가", "\u1100\u1161", "ㄱ",
    "\t", "\n", "\\", "x\\y",
]
NAMES = [
    "摄像机01", "摄像机02", "摄像机10", "北门", "南门", "东门", "西门", "通道 1", "通道 2", "通道 10",
    "球机", "枪机", "1号点", "2号点", "10号点", "A栋", "B栋", "a栋", "中国", "西安", "先", "啊", "阿",
    "爱", "Camera 01", "camera 02", "IPdome", "b", "B", "a", "A", "",
]


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")
    )


def _java_compare(pairs: list[tuple[str, str]]) -> list[int]:
    java = str(jdk_oracle.JDK / "java")
    run = subprocess.run(
        [java, "-cp", jdk_oracle.classpath("CollationOracle"), "CollationOracle", "compare"],
        input="".join(f"{_escape(a)}\t{_escape(b)}\n" for a, b in pairs),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [int(line) for line in run.stdout.split()]


def _pairs() -> list[tuple[str, str]]:
    rng = random.Random(20261225)
    pairs = [(a, b) for a in NAMES for b in NAMES]
    for _ in range(1500):
        a = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 3)))
        b = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 3)))
        pairs.append((a, b))
    for _ in range(800):
        pairs.append((rng.choice(HAN) + rng.choice(HAN), rng.choice(HAN) + rng.choice(HAN)))
    return pairs


@jdk_oracle.requires_jdk
def test_compare_matches_the_jdks_zh_collator():
    """Combining marks of the Latin script (U+0301 etc.) and Hangul jamo are in the corpus; the
    kana voiced sound marks (U+3099, U+309A), whose contraction and normalization the JDK's
    CollationElementIterator handles itself, are not (they have no element of their own; the
    docstring of fastbee/web/collation.py records the limit)."""
    pairs = _pairs()
    theirs = _java_compare(pairs)
    differences = [
        f"{a!r} vs {b!r}: port {collation.compare(a, b)}, jdk {theirs[i]}"
        for i, (a, b) in enumerate(pairs)
        if collation.compare(a, b) != theirs[i]
    ]
    assert not differences, f"{len(differences)} of {len(pairs)} differ:\n" + "\n".join(differences[:20])


def test_the_tree_sort_orders_chinese_names_by_pinyin_as_the_collator_does():
    # 北 bei < 东 dong < 南 nan < 摄 she < 西 xi: the reverse of the collator's order in the tree
    names = ["西门", "南门", "北门", "摄像机01", "东门"]
    nodes = []
    for name in names:
        node = BaseTree()
        node.name = name
        nodes.append(node)
    nodes.sort(key=cmp_to_key(_base_tree_compare_to))
    assert [node.name for node in nodes] == ["西门", "摄像机01", "南门", "东门", "北门"]


def test_a_null_name_is_the_collators_null_pointer():
    with pytest.raises(NullPointerException):
        collation.compare(None, "a")
    with pytest.raises(NullPointerException):
        _collator_compare("a", None)


def test_the_collation_table_is_current():
    run = subprocess.run(
        [sys.executable, str(ROOT / "tools/gen_collation_data.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr
