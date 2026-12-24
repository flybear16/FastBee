"""com.fastbee.generator.config.GenConfig (springboot/fastbee-plugs/fastbee-generator/src/main/java/com/fastbee/generator/config/GenConfig.java):
the ``gen`` section of generator.yml, bound into static fields."""

from __future__ import annotations

from typing import Any

import yaml

from fastbee.settings import RESOURCES

_values: dict[str, Any] | None = None


def _load() -> dict[str, Any]:
    global _values
    if _values is None:
        document = yaml.safe_load((RESOURCES / "generator.yml").read_text(encoding="utf-8")) or {}
        _values = document.get("gen") or {}
    return _values


class GenConfig:
    author: str
    packageName: str  # noqa: N815
    autoRemovePre: bool  # noqa: N815
    tablePrefix: str  # noqa: N815

    @classmethod
    def getAuthor(cls) -> str:  # noqa: N802
        return _load()["author"]

    @classmethod
    def getPackageName(cls) -> str:  # noqa: N802
        return _load()["packageName"]

    @classmethod
    def getAutoRemovePre(cls) -> bool:  # noqa: N802
        return bool(_load()["autoRemovePre"])

    @classmethod
    def getTablePrefix(cls) -> str:  # noqa: N802
        return _load()["tablePrefix"]
