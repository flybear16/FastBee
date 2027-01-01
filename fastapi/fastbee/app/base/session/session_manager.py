"""com.fastbee.base.session.SessionManager (springboot/fastbee-server/base-server/src/main/java/com/fastbee/base/session/SessionManager.java):
session管理.  The store behind it is the container's ISessionStore singleton; the MQTT broker
never routes through this class (SessionManger talks to the store directly) and the TCP/UDP
transports that build sessions here never start."""

from __future__ import annotations

import logging

from fastbee.app.common.enums.server_type import ServerType
from fastbee.web import container

log = logging.getLogger("fastbee.base.SessionManager")


class SessionManager:
    def __init__(self, sessionKeys: type | None = None, sessionListener=None) -> None:  # noqa: N803
        self.sessionKeys = sessionKeys
        self.sessionListener = sessionListener
        # private static ISessionStore sessionStore = SpringUtils.getBean(ISessionStore.class)
        self.sessionStore = container.bean("com.fastbee.base.service.ISessionStore")

    # /** 获取Session */
    def getSession(self, clientId: str | None):  # noqa: N802
        return self.sessionStore.getSession(clientId)

    # /** 获取所有session */
    def all(self):
        return self.sessionStore.getSessionMap().values()

    # /** 新建session TCP */ newInstance(channel) and 新建session UDP newInstance(channel, sender,
    # remover): the two overloads, told apart by the remover argument
    def newInstance(self, channel, sender=None, remover=None):  # noqa: N802
        udp = remover is not None
        if sender is None:
            sender = channel.remoteAddress()
        session = _new_udp_session(self, channel, sender, remover) if udp else _new_session(self, channel, sender)
        if self.sessionListener is not None:
            try:
                self.sessionListener.sessionCreated(session)
            except Exception as e:  # noqa: BLE001
                log.error("sessionCreated", exc_info=e)
        return session

    # /** 设备端离线 */
    def remove(self, session) -> None:  # noqa: N802
        self.sessionStore.cleanSession(session.clientId)
        if self.sessionListener is not None:
            try:
                # 设备状态业务处理
                self.sessionListener.sessionDestroyed(session)
            except Exception as e:  # noqa: BLE001
                log.error("设备端离线异常", exc_info=e)

    # /** 设备端上线 */
    def add(self, session) -> None:  # noqa: N802
        self.sessionStore.storeSession(session.clientId.upper(), session)
        if self.sessionListener is not None:
            try:
                self.sessionListener.sessionRegistered(session)
            except Exception as e:  # noqa: BLE001
                log.error("设备端注册", exc_info=e)

    def getSessionKeys(self):  # noqa: N802
        return self.sessionKeys


def _new_session(manager: SessionManager, channel, sender):
    """new Session(sessionManager, channel, sender, s -> { channel.close(); return true; },
    false, ServerType.TCP): the Session second constructor, its remover closing the channel."""
    from fastbee.app.base.session.session import Session
    from fastbee.app.common.utils.date_utils import getNowDate, getTimestamp

    session = Session()
    session.channel = channel
    session.creationTime = getTimestamp()
    session.lastAccessTime = session.creationTime
    session.sessionManager = manager
    session.remoteAddress = sender
    session.remoteAddressStr = repr(sender)
    session.udp = False
    session.serverType = ServerType.TCP
    session.ip = sender.getHostString()
    session.connected = True
    session.connected_at = getNowDate()
    return session


def _new_udp_session(manager: SessionManager, channel, sender, remover):
    from fastbee.app.base.session.session import Session
    from fastbee.app.common.enums.server_type import ServerType
    from fastbee.app.common.utils.date_utils import getNowDate, getTimestamp

    session = Session()
    session.channel = channel
    session.creationTime = getTimestamp()
    session.lastAccessTime = session.creationTime
    session.sessionManager = manager
    session.remoteAddress = sender
    session.remoteAddressStr = repr(sender)
    session.remover = remover
    session.udp = True
    session.serverType = ServerType.UDP
    session.ip = sender.getHostString()
    session.connected = True
    session.connected_at = getNowDate()
    return session
