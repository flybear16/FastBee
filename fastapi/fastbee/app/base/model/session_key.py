"""com.fastbee.base.model.SessionKey (springboot/fastbee-server/base-server/src/main/java/com/fastbee/base/model/SessionKey.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class SessionKey(JavaEnum):
    __java_name__ = "com.fastbee.base.model.SessionKey"
    __constants__ = ('DeviceMsg',)

    DeviceMsg = 'DeviceMsg'

SessionKey.DeviceMsg = SessionKey('DeviceMsg')
