"""com.fastbee.mqtt.manager.SessionManger (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/SessionManger.java):
the removeClient the kick-out endpoint calls.  Everything behind a live channel — closing it,
marking the device offline in the cache and over WebSocket — is the broker phase: until then the
store is the only state, and the status push of a removed client logs instead."""

from __future__ import annotations

import logging

from fastbee.app.base.service.i_session_store import ISessionStore
from fastbee.app.base.session.session import Session
from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.utils.string_utils import isEmpty
from fastbee.web import container
from fastbee.web.errors import ServiceException

log = logging.getLogger("fastbee.SessionManger")


class SessionManger:
    @staticmethod
    def removeClient(clientId: str | None) -> None:  # noqa: N802
        # private static ISessionStore sessionStore = SpringUtils.getBean(ISessionStore.class)
        sessionStore: ISessionStore = container.bean("com.fastbee.base.service.ISessionStore")  # noqa: N806
        log.debug("=>移除客户端,clientId=%s", clientId)
        try:
            if (
                isEmpty(clientId)
                or not sessionStore.containsKey(clientId)
                or clientId.endswith(FastBeeConstant.SERVER.WS_PREFIX)
                or clientId.endswith(FastBeeConstant.SERVER.FAST_PHONE)
            ):
                return
            session = sessionStore.getSession(clientId)
            if _handle_context(session):
                log.error("移除客户端失败,客户端未注册!")
                return
            # 关闭通道: session.getHandlerContext().close(), the broker phase's channel
            log.debug("kick out %s (no channel yet, broker phase P4)", clientId)
            # 移除client
            sessionStore.cleanSession(clientId)
            # 发送至MQ,设备下线: buildStatusMsg + updateDeviceStatusCache + pushDeviceStatus,
            # which need the runtime the broker phase brings
        except ServiceException:
            raise
        except Exception as e:  # noqa: BLE001
            raise ServiceException("移除客户端失败,message=" + str(e)) from e


def _handle_context(session: Session | None) -> bool:
    """null == session || null == session.getHandlerContext(); the ported session carries no
    channel until the broker phase, so a stored session answers true, as a channel-less one does."""
    if session is None:
        return True
    return getattr(session, "handlerContext", None) is None
