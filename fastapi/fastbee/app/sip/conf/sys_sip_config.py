"""com.fastbee.sip.conf.SysSipConfig (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/conf/SysSipConfig.java).

The @ConfigurationProperties(prefix = "sip") binding: the fields are read from the `sip` section
of the same application*.yml files at startup (fastbee.settings.settings is the merged tree)."""

from __future__ import annotations

from typing import Any

from fastbee.web.jackson import Field, JavaBean


class SysSipConfig(JavaBean):
    __java_name__ = "com.fastbee.sip.conf.SysSipConfig"

    __fields__ = (
        Field("enabled", "boolean", False, "enabled"),
        Field("ip", "String", None, "ip"),
        Field("port", "Integer", None, "port"),
        Field("domain", "String", None, "domain"),
        Field("id", "String", None, "id"),
        Field("password", "String", None, "password"),
    )

    def __init__(self) -> None:
        from fastbee.settings import settings

        section: dict | None = settings.get("sip")
        section = section or {}
        self.enabled = bool(section.get("enabled", False))
        self.ip = _text(section.get("ip"))
        self.port = None if section.get("port") is None else int(section["port"])
        self.domain = _text(section.get("domain"))
        self.id = _text(section.get("id"))
        self.password = _text(section.get("password"))

    def isEnabled(self) -> bool:  # noqa: N802
        return self.enabled


def _text(value: Any) -> str | None:
    if value is None:
        return None
    return ("true" if value else "false") if isinstance(value, bool) else str(value)
