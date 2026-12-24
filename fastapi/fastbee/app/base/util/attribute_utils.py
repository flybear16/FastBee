"""com.fastbee.base.util.AttributeUtils (springboot/fastbee-server/base-server/src/main/java/com/fastbee/base/util/AttributeUtils.java):
channel和pipeline桥梁Attribute信息构建, the session and clientId each connection carries on
its channel."""

from __future__ import annotations

from typing import Any

# AttributeKey.valueOf("session") / valueOf("clientId"): the channel attribute store is a dict
SESSION_KEY = "session"
CLIENT_ID_KEY = "clientId"


# /*添加session*/
def setSession(channel: Any, session: Any) -> None:  # noqa: N802
    channel.attrs[SESSION_KEY] = session


# /*获取session*/
def getSession(channel: Any) -> Any:  # noqa: N802
    return channel.attrs.get(SESSION_KEY)


# /*添加clientId*/
def setClientId(channel: Any, clientId: str) -> None:  # noqa: N802
    channel.attrs[CLIENT_ID_KEY] = clientId


# /*获取clientId*/
def getClientId(channel: Any) -> str | None:  # noqa: N802
    return channel.attrs.get(CLIENT_ID_KEY)


# the Java static-method call sites: AttributeUtils.setSession(...) reads the functions above
class AttributeUtils:
    setSession = staticmethod(setSession)  # noqa: N815
    getSession = staticmethod(getSession)  # noqa: N815
    setClientId = staticmethod(setClientId)  # noqa: N815
    getClientId = staticmethod(getClientId)  # noqa: N815
