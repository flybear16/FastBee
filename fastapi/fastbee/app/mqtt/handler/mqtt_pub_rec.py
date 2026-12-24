"""com.fastbee.mqtt.handler.MqttPubRec (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttPubRec.java):
消息等级=Qos2 发布消息收到 交付第一步."""

from __future__ import annotations

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.web import container


class MqttPubRec(MqttHandler):
    # @Process(type = MqttMessageType.PUBREC)
    PROCESS_TYPE = MqttMessageType.PUBREC

    def __init__(self) -> None:
        self.messageStore = container.bean("com.fastbee.mqtt.service.IMessageStore")  # noqa: N815

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        from fastbee.app.mqtt.manager.response_manager import ResponseManager
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        variableHeader = MqttMessageUtils.getIdVariableHeader(message)  # noqa: N806
        # clientId
        clientId = AttributeUtils.getClientId(ctx.channel())  # noqa: F841 -- read and dropped, as in Java
        session = AttributeUtils.getSession(ctx.channel())
        # 获取packetId
        messageId = variableHeader.messageId
        # /*释放消息*/
        self.messageStore.removePubMsg(messageId)
        self.messageStore.saveRelOutMsg(messageId)
        # 回复REL 进入第二阶段
        mqttMessage = MqttMessageUtils.buildPubRelMessage(message)  # noqa: N806
        ResponseManager.responseMessage(session, mqttMessage, True)
        # /*更新平台ping*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.updatePing(session.clientId)
