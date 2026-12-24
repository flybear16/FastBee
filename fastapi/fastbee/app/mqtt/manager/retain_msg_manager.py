"""com.fastbee.mqtt.manager.RetainMsgManager (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/RetainMsgManager.java):
保存topic的retain消息, the in-memory retained map.  The stored payload is what Java stores: an
array of the payload's length that was never filled from the content — zero bytes on the wire
for a later subscriber, the Java bug kept."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("fastbee.RetainMsgManager")

# /*保存topic的retain消息*/ — Java's static ConcurrentHashMap
retainMap: dict[str, Any] = {}


class RetainMsgManager:

    # /** 推送保留信息到订阅客户端 */
    @staticmethod
    def pushMessage(message) -> None:  # noqa: N802
        if message is None or not message.fixedHeader().isRetain:
            return
        empty = bytearray(message.payload().readableBytes())  # new byte[readableBytes()], never filled
        if len(empty) > 0:
            from fastbee.app.mqtt.model.retain_message import RetainMessage

            retainMsg = RetainMessage(
                topic=message.variableHeader().topicName,
                message=empty,
                qos=message.fixedHeader().qosLevel.value,
            )
            retainMap[message.variableHeader().topicName] = retainMsg
        else:
            retainMap.pop(message.variableHeader().topicName, None)

    @staticmethod
    def getSize() -> int:  # noqa: N802
        return len(retainMap)

    # /** 获取消息 */
    @staticmethod
    def getRetain(topic: str):  # noqa: N802
        return retainMap.get(topic)
