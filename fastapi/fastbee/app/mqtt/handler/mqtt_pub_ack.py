"""com.fastbee.mqtt.handler.MqttPubAck (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttPubAck.java):
消息等级=Qos1,收到发布消息确认."""

from __future__ import annotations

import logging

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.web import container

log = logging.getLogger("fastbee.MqttPubAck")


class MqttPubAck(MqttHandler):
    # @Process(type = MqttMessageType.PUBACK)
    PROCESS_TYPE = MqttMessageType.PUBACK

    def __init__(self) -> None:
        self.messageStore = container.bean("com.fastbee.mqtt.service.IMessageStore")  # noqa: N815

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        ackMessage = message
        # PacketId
        packetId = ackMessage.variableHeader().messageId
        session = AttributeUtils.getSession(ctx.channel())
        # Qos1 的存储消息释放
        self.messageStore.removePubMsg(packetId)
        # /*更新平台ping*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.updatePing(session.clientId)
