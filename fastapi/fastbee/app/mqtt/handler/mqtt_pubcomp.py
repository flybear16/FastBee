"""com.fastbee.mqtt.handler.MqttPubcomp (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttPubcomp.java):
消息等级=Qos2 发布消息完成."""

from __future__ import annotations

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.web import container


class MqttPubcomp(MqttHandler):
    # @Process(type = MqttMessageType.PUBCOMP)
    PROCESS_TYPE = MqttMessageType.PUBCOMP

    def __init__(self) -> None:
        self.messageStore = container.bean("com.fastbee.mqtt.service.IMessageStore")  # noqa: N815

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        variableHeader = MqttMessageUtils.getIdVariableHeader(message)  # noqa: N806
        session = AttributeUtils.getSession(ctx.channel())
        # 获取packetId
        messageId = variableHeader.messageId
        self.messageStore.removeRelOutMsg(messageId)
        # /*更新平台ping*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.updatePing(session.clientId)
