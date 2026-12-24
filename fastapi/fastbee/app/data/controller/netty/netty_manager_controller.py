"""com.fastbee.data.controller.netty.NettyManagerController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/netty/NettyManagerController.java):
NETTY客户端可视化, the client list of the session store and the kick-out.  The store is empty
until the broker phase, so a serverCode query answers an empty list where the oracle's broker has
its own client in the store; the kick-out and the no-serverCode NPE are the same."""

from __future__ import annotations

from fastbee.app.base.session.session import Session
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.gateway.mq.topics import Topics
from fastbee.app.common.utils.string_utils import isEmpty
from fastbee.app.mqtt.manager.client_manager import clientTopicMap
from fastbee.app.mqtt.manager.session_manger import SessionManger
from fastbee.web import container
from fastbee.web.errors import JavaError, NullPointerException
from fastbee.web.jackson import AjaxResult


class NettyManagerController(BaseController):
    def __init__(self) -> None:
        self.sessionStore = container.bean("com.fastbee.base.service.ISessionStore")  # noqa: N815

    def clients(  # netty客户端列表
        self,
        pageSize: int | None = None,  # noqa: N803
        pageNum: int | None = None,  # noqa: N803
        clientId: str | None = None,  # noqa: N803
        serverCode: str | None = None,  # noqa: N803
        isClient: int | None = None,  # noqa: N803
    ) -> AjaxResult:
        sessions: list[Session] = []
        if isEmpty(clientId):
            sourceMap = self.sessionStore.getSessionMap()
            selectMap: dict[str, Session] = {}
            for key, value in sourceMap.items():
                if _java_equals(serverCode, value.serverType.code):
                    if isClient is not None and isClient == 1:
                        if (
                            not key.startswith("server")
                            and not key.startswith("web")
                            and not key.startswith("phone")
                            and not key.startswith("test")
                        ):
                            selectMap[key] = value
                    else:
                        selectMap[key] = value
            # listPage(selectMap, pageSize, pageNum): the primitive int parameters unbox, in order
            sessionMap = self.sessionStore.listPage(selectMap, _unbox(pageSize), _unbox(pageNum))
            result = list(sessionMap.values())
            for session in result:
                _with_topics(session)
                sessions.append(session)
            return AjaxResult.success_total(sessions, len(selectMap))
        result: list[Session] = []
        session = self.sessionStore.getSession(clientId)
        if session is not None:
            _with_topics(session)
            if _java_equals(serverCode, session.serverType.code):
                result.append(session)
        return AjaxResult.success_total(result, len(result))

    def clientOut(self, clientId: str | None) -> AjaxResult:  # noqa: N802, N803  # netty客户端踢出
        session = self.sessionStore.getSession(clientId)
        if session is None:  # Optional.ofNullable(session).orElseThrow(SecurityException)
            raise JavaError("客户端不存在", "java.lang.SecurityException")
        SessionManger.removeClient(clientId)
        return AjaxResult.success()


def _with_topics(session: Session) -> None:
    """the topic map of a session, written back onto it."""
    topicMap = clientTopicMap.get(session.clientId)
    if topicMap is not None:
        topicsList = []
        for topic in topicMap.keys():
            tBo = Topics()
            tBo.topicName = topic
            topicsList.append(tBo)
        session.topics = topicsList
        session.topicCount = len(topicMap)
    else:
        session.topicCount = 0


def _java_equals(left: str | None, right: str | None) -> bool:
    """serverCode.equals(...): a null receiver is a NullPointerException."""
    if left is None:
        raise NullPointerException(None)
    return left == right


def _unbox(value):
    if value is None:
        raise NullPointerException(None)
    return value
