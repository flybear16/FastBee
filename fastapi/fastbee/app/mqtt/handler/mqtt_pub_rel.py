"""com.fastbee.mqtt.handler.MqttPubRel (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttPubRel.java):
消息等级=Qos2 发布消息释放 PUBREL."""

from __future__ import annotations

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.web import container


class MqttPubRel(MqttHandler):
    # @Process(type = MqttMessageType.PUBREL)
    PROCESS_TYPE = MqttMessageType.PUBREL

    def __init__(self) -> None:
        self.messageStore = container.bean("com.fastbee.mqtt.service.IMessageStore")  # noqa: N815

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        from fastbee.app.mqtt.manager.response_manager import ResponseManager
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        variableHeader = MqttMessageUtils.getIdVariableHeader(message)  # noqa: N806
        session = AttributeUtils.getSession(ctx.channel())
        # 获取packetId
        messageId = variableHeader.messageId
        self.messageStore.removeRelInMsg(messageId)
        mqttMessage = MqttMessageUtils.buildPubCompMessage(message)  # noqa: N806
        ResponseManager.responseMessage(session, mqttMessage, True)
        # /*更新本地ping时间*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.updatePing(session.clientId)
