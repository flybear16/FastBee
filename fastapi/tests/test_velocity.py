"""The ported Velocity (fastbee/app/generator/util/velocity.py) against the real engine.

tests/fixtures/velocity/probes.json holds templates and what Velocity 2.3 rendered them to
(tests/oracle/VelocityOracle.java over the boot jar's velocity-engine-core, JDK 8).  With the
oracle built, ``--oracle`` renders them again instead of trusting the fixture:

    javac -cp <velocity-engine-core-2.3.jar>:<slf4j-api.jar>:<commons-lang3.jar> \\
        -d /tmp/voracle tests/oracle/VelocityOracle.java
    .venv/bin/python -m pytest tests/test_velocity.py --oracle
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from fastbee.app.generator.util.velocity import Template, merge

PROBES = Path(__file__).parent / "fixtures/velocity/probes.json"
ORACLE = Path("/tmp/voracle")


class Tbl:
    """The $table of the oracle: a bean with the getters and the method the templates use."""

    crud = True
    options = "{}"
    className = "Demo"

    def __init__(self) -> None:
        self.pk = {
            "columnName": "demo_id",
            "javaField": "demoId",
            "javaType": "Long",
            "columnComment": "主键",
            "htmlType": "input",
            "dictType": None,
            "queryType": "EQ",
            "pk": True,
            "list": True,
            "query": False,
            "insert": False,
            "edit": False,
            "superColumn": False,
        }
        self.name = {
            "columnName": "demo_name",
            "javaField": "demoName",
            "javaType": "String",
            "columnComment": "名称（备注）",
            "htmlType": "select",
            "dictType": "sys_yes_no",
            "queryType": "LIKE",
            "pk": False,
            "list": True,
            "query": True,
            "insert": True,
            "edit": True,
            "superColumn": False,
        }
        self.remark = {
            "columnName": "remark",
            "javaField": "remark",
            "javaType": "String",
            "columnComment": None,
            "htmlType": "textarea",
            "dictType": "",
            "queryType": "EQ",
            "pk": False,
            "list": False,
            "query": False,
            "insert": True,
            "edit": True,
            "superColumn": True,
        }
        self.columns = [self.pk, self.name, self.remark]
        self.menuIds = [1900000000000000000 + i for i in range(1, 7)]

    def isSuperColumn(self, javaField: str) -> bool:  # noqa: N802
        return javaField in ("parentId", "remark", "createBy")

    def getMenuIds(self) -> list:  # noqa: N802
        return self.menuIds

    def getClassName(self) -> str:  # noqa: N802
        return self.className

    def isCrud(self) -> bool:  # noqa: N802
        return self.crud

    def getColumns(self) -> list:  # noqa: N802
        return self.columns


def context() -> dict:
    table = Tbl()
    return {
        "table": table,
        "columns": table.columns,
        "pkColumn": table.pk,
        "column": table.name,
        "dicts": "'sys_yes_no', 'sys_normal_disable'",
        "Author": "kerwincui",
        "author": "kerwincui",
        "datetime": "2026-12-23 22:00:00",
        "functionName": "演示",
        "emptyString": "",
        "number": 3,
        "negNumber": -1,
        "flagTrue": True,
        "flagFalse": False,
        "emptyList": [],
        "importList": set(),
        "strings": ["a", "b"],
    }


def probes() -> dict:
    return json.loads(PROBES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(probes()))
def test_probe_renders_as_velocity_23_does(name: str) -> None:
    probe = probes()[name]
    assert Template(probe["template"]).merge(context()) == probe["expected"]


@pytest.mark.skipif(not (ORACLE / "VelocityOracle.class").exists(), reason="the oracle is not built")
def test_fixture_still_matches_the_engine() -> None:
    """The fixture against a fresh render of velocity-engine-core 2.3."""
    for name, probe in probes().items():
        rendered = subprocess.run(
            ["java", "-cp", str(ORACLE) + ":" + _libs(), "VelocityOracle"],
            input=probe["template"].encode(),
            capture_output=True,
            check=True,
            env={**os.environ, "PATH": "/home/east/jdks/jdk8u504-b01/bin:" + os.environ["PATH"]},
        ).stdout.decode()
        assert rendered == probe["expected"], name


def _libs() -> str:
    lib = Path(__file__).resolve().parent.parent / ".run/bootjar/BOOT-INF/lib"
    return ":".join(
        str(lib / jar)
        for jar in ("velocity-engine-core-2.3.jar", "slf4j-api-1.7.36.jar", "commons-lang3-3.12.0.jar")
    )


def test_merge_renders_once() -> None:
    assert merge("Hello $name!", {"name": "World"}) == "Hello World!"
