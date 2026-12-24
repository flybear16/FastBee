"""com.fastbee.mqtt.manager.ClientManager (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/ClientManager.java):
客户端管理, the topic -> subscriber routing maps, the liveness map and the fan-out.  The maps
are the module level dicts (Java's static ConcurrentHashMaps); the client list of the admin API
reads clientTopicMap directly."""

from __future__ import annotations

import logging
from typing import Any

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.utils.date_utils import getTimestamp
from fastbee.app.common.utils.gateway.mq.topics_utils import TopicsUtils

log = logging.getLogger("fastbee.ClientManager")

# /*topic本地缓存*/
topicMap: dict[str, dict[str, Any]] = {}
# /*客户端最后一次ping时间，设备不正常断开判断*/
pingMap: dict[str, int] = {}
# /*客户端与topic关联本地缓存*/
clientTopicMap: dict[str, dict[str, bool]] = {}


class ClientManager:
    # /** 将client的上下文相关信息添加到映射关系表中 */
    @staticmethod
    def push(topic: str, session) -> None:  # noqa: N802
        try:
            # /*处理topic对应的topic*/
            clientMap = topicMap.get(topic)
            if not clientMap:  # StringUtils.isEmpty(clientMap)
                clientMap = {}
            clientMap[session.clientId] = session
            topicMap[topic] = clientMap

            # /*处理client对应的所有topic*/
            topicsMap = None
            if session.clientId in clientTopicMap:
                topicsMap = clientTopicMap[session.clientId]
                if topic not in topicsMap:
                    topicsMap[topic] = True
            else:
                topicsMap = {}
                topicsMap[topic] = True
                clientTopicMap[session.clientId] = topicsMap
        except Exception as e:  # noqa: BLE001
            log.error("=>clientId映射topic出现异常:%s,e=", str(e), exc_info=e)

    # /** 清理对应client下的所有数据 */
    @staticmethod
    def remove(clientId: str) -> None:  # noqa: N802
        try:
            # /*移除client对应的topic*/
            topics = clientTopicMap.get(clientId)
            if topics is not None:
                # /*从topic中移除client*/
                for key in topics.keys():
                    clientMap = topicMap.get(key)
                    if not clientMap:  # CollectionUtils.isEmpty(clientMap)
                        continue
                    clientMap.pop(clientId, None)
                clientTopicMap.pop(clientId, None)
            pingMap.pop(clientId, None)
        except Exception as e:  # noqa: BLE001
            log.warn("=>移除client[%s]异常", str(e))

    # /** 客户端取消订阅 删除指定topic下的指定client */
    @staticmethod
    def unsubscribe(topic: str, session) -> None:  # noqa: N802
        try:
            clientMap = topicMap.get(topic)
            if not clientMap:  # StringUtils.isEmpty(clientMap)
                return
            s = clientMap.get(session.clientId)
            if s is None:
                return
            clientMap.pop(session.clientId, None)
        except Exception as e:  # noqa: BLE001
            log.error("=>客户端取消订阅异常:%s", str(e))

    # /** 将消息发送到指定topic下的所有client上去 */
    @staticmethod
    def pubTopic(msg) -> None:  # noqa: N802
        topic = msg.variableHeader().topicName
        topicList = TopicsUtils.searchTopic(topic)
        if topicList is None:  # a null list: Java's for-each NPEs
            from fastbee.web.errors import NullPointerException

            raise NullPointerException(None)
        for itemTopic in topicList:
            clientMap = topicMap.get(itemTopic)
            if not clientMap:  # StringUtils.isEmpty(clientMap)
                continue
            for session in list(clientMap.values()):
                clientId = session.clientId
                if not ClientManager.validClient(clientId):
                    # /*ws的客户端不正常断开连接后，直接移除所有信息*/
                    # if (session.getClientId().startsWith(FastBeeConstant.SERVER.WS_PREFIX)) {
                    #     log.debug("=>移除ws客户端,clientId={}", session);
                    #     remove(clientId);
                    # }
                    log.warn("=>%s不在线", clientId)
                    continue
                from fastbee.app.mqtt.manager.response_manager import ResponseManager

                ResponseManager.publishClients(msg, session)

    # /** 更新客户端在线时间，给客户端发送消息时用这个看客户端最近是否在线 用来判断设备不正常掉线没有应答服务器的情况 */
    @staticmethod
    def updatePing(clientId: str | None) -> None:  # noqa: N802
        pingMap[clientId] = getTimestamp()

    # /** 平台判定设备状态 Ping客户端是否在线 */
    @staticmethod
    def validClient(clientId: str) -> bool:  # noqa: N802
        currTime = getTimestamp()
        # /*获取客户端连接时，时间*/
        timestamp = pingMap.get(clientId)
        if timestamp is None:
            return False
        # 当设备缓存的心跳时间大于 平台判断时间 1.5f  表示设备不正常断开了服务器
        if currTime - timestamp > FastBeeConstant.SERVER.DEVICE_PING_EXPIRED:
            # pingMap.remove(clientId);
            # SessionManger.removeClient(clientId);
            return False
        return True
