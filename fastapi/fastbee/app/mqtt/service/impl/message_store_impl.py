"""com.fastbee.mqtt.service.impl.MessageStoreImpl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/service/impl/MessageStoreImpl.java):
Retain will Qos12消息存储接口 -TODO 后续Redis处理, the QoS bookkeeping maps, all in memory."""

from __future__ import annotations

from fastbee.app.common.utils.gateway.mq.topics_utils import TopicsUtils
from fastbee.app.mqtt.model.client_message import ClientMessage


class MessageStoreImpl:
    def __init__(self) -> None:
        # /** 存储消息,保留消息，遗留消息 */
        self.willOrRetainMap: dict[str, ClientMessage] = {}  # noqa: N815
        # /** Qos2 Pub消息 */
        self.publishMap: dict[int, ClientMessage] = {}  # noqa: N815
        # /** Qos2 REL IN消息 */
        self.outRelSet: set[int] = set()  # noqa: N815
        # /** Qos2 REL out */
        self.inRelSet: set[int] = set()  # noqa: N815

    # /** 存储控制包 */
    def storeMessage(self, topic: str, clientMessage: ClientMessage) -> None:  # noqa: N802
        self.willOrRetainMap[topic] = clientMessage

    # /** 清除topic下的所有消息 */
    def cleanTopic(self, topic: str) -> None:  # noqa: N802
        self.willOrRetainMap.pop(topic, None)

    # /** 根据clientId清除消息 */
    def removeMessage(self, clientId: str) -> None:  # noqa: N802
        for entry in list(self.willOrRetainMap.items()):
            if entry[1].clientId == clientId:
                self.willOrRetainMap.pop(entry[0], None)

    # /** 匹配主题过滤器，匹配消息 */
    def searchMessages(self, topicFilter: str) -> list[ClientMessage]:  # noqa: N802
        messageList = []
        for topic in list(self.willOrRetainMap.keys()):
            if TopicsUtils.matchTopic(topic, topicFilter):
                messageList.append(self.willOrRetainMap[topic])
        return messageList

    # /** 保存 clientMessage */
    def savePubMsg(self, messageId: int, clientMessage: ClientMessage) -> None:  # noqa: N802
        self.publishMap[messageId] = clientMessage

    # /** 移除 */
    def removePubMsg(self, messageId: int) -> None:  # noqa: N802
        self.publishMap.pop(messageId, None)

    # /** 保存 REL IN */
    def saveRelInMsg(self, messageId: int) -> None:  # noqa: N802
        self.inRelSet.add(messageId)

    # /** 保存 REL OUT */
    def saveRelOutMsg(self, messageId: int) -> None:  # noqa: N802
        self.outRelSet.add(messageId)

    # /** 移除 */
    def removeRelInMsg(self, messageId: int) -> None:  # noqa: N802
        self.inRelSet.discard(messageId)

    # /** 移除 */
    def removeRelOutMsg(self, messageId: int) -> None:  # noqa: N802
        self.outRelSet.discard(messageId)

    # /** 判断Rel out是否包含消息id */
    def outRelContains(self, messageId: int) -> bool:  # noqa: N802
        return messageId in self.outRelSet
