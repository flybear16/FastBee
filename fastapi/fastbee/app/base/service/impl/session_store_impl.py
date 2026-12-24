"""com.fastbee.base.service.impl.SessionStoreImpl (springboot/fastbee-server/base-server/src/main/java/com/fastbee/base/service/impl/SessionStoreImpl.java):
内存存储服务会话, the in-memory map one entry per connected client.  The broker phase fills it;
until then it holds what nothing has put in."""

from __future__ import annotations

from fastbee.app.base.session.session import Session


class SessionStoreImpl:
    def __init__(self) -> None:
        # ConcurrentHashMap<String, Session>: insertion-ordered here, as the LinkedHashMap page reads it
        self._sessionMap: dict[str, Session] = {}

    # MQTT会话存储
    def storeSession(self, clientId: str, session: Session) -> None:  # noqa: N802
        self._sessionMap[clientId] = session

    # 根据客户端标识获取相应会话
    def getSession(self, clientId: str | None) -> Session | None:  # noqa: N802
        return self._sessionMap.get(clientId)

    # 清除历史会话状态
    def cleanSession(self, clientId: str) -> None:  # noqa: N802
        self._sessionMap.pop(clientId, None)

    # 根据客户端标识查看是否存在该会话
    def containsKey(self, clientId: str | None) -> bool:  # noqa: N802
        return clientId in self._sessionMap

    # 获取集合
    def getSessionMap(self) -> dict[str, Session]:  # noqa: N802
        return self._sessionMap

    # map分页（从1开始）: the entries from (currentPage-1)*pageSize, pageSize of them.
    def listPage(self, sourceMap: dict[str, Session], pageSize: int, currentPage: int) -> dict[str, Session]:  # noqa: N802, A002
        map: dict[str, Session] = {}  # noqa: N806
        if len(sourceMap) > 0:
            flag = 0
            size = 0
            curr_idx = (currentPage - 1) * pageSize if currentPage > 1 else 0
            for ass, list_km in sourceMap.items():  # noqa: A002
                if flag >= curr_idx:
                    if size < pageSize:
                        map[ass] = list_km
                    else:
                        break  # return, out of the lambda: the rest is skipped
                    size += 1
                flag += 1
        return map
