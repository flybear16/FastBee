"""OSHI (oshi-core 6.6.5), the host reading library behind com.fastbee.framework.web.domain.Server
(fastbee.app.framework.web.domain.server).  Only what Server.copyTo() calls is ported, and only
for Linux; the readings live in fastbee.oshi.linux under their Java names."""

from fastbee.oshi.linux import SystemInfo

__all__ = ["SystemInfo"]
