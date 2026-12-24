"""com.fastbee.mqtt.utils.MqttMessageUtils (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/utils/MqttMessageUtils.java):
服务器应答信息构建, the CONNACK/PINGRESP/SUBACK/UNSUBACK/PUBxx builders and the device status
model a connect or disconnect reports."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.core.mq.device_status_bo import DeviceStatusBo
from fastbee.app.common.enums.device_status import DeviceStatus
from fastbee.app.common.utils.date_utils import getNowDate
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message import ByteBuf, MqttMessage
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.codec.mqtt_variable_headers import (
    MqttConnAckVariableHeader,
    MqttMessageIdVariableHeader,
)


class MqttMessageUtils:

    # /** 服务器确认连接应答消息 CONNACK */
    @staticmethod
    def buildConntAckMessage(code, sessionPresent: bool) -> Any:  # noqa: N802
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.CONNACK)
        variableHeader = MqttConnAckVariableHeader(code, sessionPresent)
        from fastbee.app.mqtt.codec.mqtt_message import MqttConnAckMessage

        return MqttConnAckMessage(fixedHeader, variableHeader)

    # /** 设备ping(心跳信息)应答 PINGRESP */
    @staticmethod
    def buildPingResp() -> MqttMessage:  # noqa: N802
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.PINGRESP)
        return MqttMessage(fixedHeader)

    # /** 取消订阅消息应答 UNSUBACK */
    @staticmethod
    def buildUnsubAckMessage(message: MqttMessage) -> Any:  # noqa: N802
        # /*构建固定报文*/
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.UNSUBACK)
        from fastbee.app.mqtt.codec.mqtt_message import MqttUnsubAckMessage

        return MqttUnsubAckMessage(fixedHeader, MqttMessageUtils.getIdVariableHeader(message))

    # /** 订阅确认应答 SUBACK */
    @staticmethod
    def buildSubAckMessage(message: MqttMessage) -> Any:  # noqa: N802
        # /*构建固定报文*/
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.SUBACK)
        # /*构建可变报文*/
        from fastbee.app.mqtt.codec.mqtt_message import MqttSubAckMessage, MqttSubscribeMessage
        from fastbee.app.mqtt.codec.mqtt_payloads import MqttSubAckPayload

        mqttSubscribeMessage: MqttSubscribeMessage = message

        # /*获取订阅topic的Qos*/
        topics = {
            subscription.topicName() for subscription in mqttSubscribeMessage.payload().topicSubscriptions
        }
        grantedQos = []  # noqa: N806
        for i in range(len(topics)):
            grantedQos.append(mqttSubscribeMessage.payload().topicSubscriptions[i].qualityOfService().value)
        # /*负载*/
        payload = MqttSubAckPayload(grantedQos)
        return MqttSubAckMessage(fixedHeader, MqttMessageUtils.getIdVariableHeader(message), payload)

    # /** 构建推送应答消息 PUBLISH */
    @staticmethod
    def buildPublishMessage(msg: Any, packageId: int) -> Any:  # noqa: N802
        # /*报文固定头*/
        fixedHeader = MqttFixedHeader(MqttMessageType.PUBLISH, msg.dup, msg.qos, False, 0)
        # /*报文可变头*/
        from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttPublishVariableHeader

        variableHeader = MqttPublishVariableHeader(msg.topicName, packageId)
        # /*负载*/
        payload = ByteBuf(b"") if msg.payload is None else ByteBuf(bytes(msg.payload))
        # /*完整报文，固定头+可变头+payload*/
        from fastbee.app.mqtt.codec.mqtt_message import MqttPublishMessage

        return MqttPublishMessage(fixedHeader, variableHeader, payload)

    # /** Qos1 收到发布消息确认 无负载 PUBACK */
    @staticmethod
    def buildAckMessage(message: MqttMessage) -> Any:  # noqa: N802
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.PUBACK)
        from fastbee.app.mqtt.codec.mqtt_message import MqttPubAckMessage

        return MqttPubAckMessage(fixedHeader, MqttMessageUtils.getIdVariableHeader(message))

    # /** Qos2 发到消息收到 无负载 PUBREC */
    @staticmethod
    def buildPubRecMessage(message: MqttMessage) -> MqttMessage:  # noqa: N802
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.PUBREC)
        return MqttMessage(fixedHeader, MqttMessageUtils.getIdVariableHeader(message))

    # /** Qos2 发布消息释放 PUBREL */
    @staticmethod
    def buildPubRelMessage(message: MqttMessage) -> MqttMessage:  # noqa: N802
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.PUBREL)
        return MqttMessage(fixedHeader, MqttMessageUtils.getIdVariableHeader(message))

    # /** Qos2 发布消息完成 PUBCOMP */
    @staticmethod
    def buildPubCompMessage(message: MqttMessage) -> MqttMessage:  # noqa: N802
        fixedHeader = MqttMessageUtils.buildFixedHeader(MqttMessageType.PUBCOMP)
        return MqttMessage(fixedHeader, MqttMessageUtils.getIdVariableHeader(message))

    # /** 固定头定制 */
    @staticmethod
    def buildFixedHeader(messageType: MqttMessageType) -> MqttFixedHeader:  # noqa: N802
        return MqttFixedHeader(messageType, False, MqttQoS.AT_MOST_ONCE, False, 0)

    # /** 构造MqttMessageIdVariableHeader */
    @staticmethod
    def getIdVariableHeader(mqttMessage: MqttMessage) -> MqttMessageIdVariableHeader:  # noqa: N802
        idVariableHeader = mqttMessage.variableHeader()
        return getattr(MqttMessageIdVariableHeader, "from")(idVariableHeader.messageId)

    # /*构造返回MQ的设备状态model*/
    @staticmethod
    def buildStatusMsg(ctx, clientId: str, status: DeviceStatus, ip: str | None) -> DeviceStatusBo:  # noqa: N802
        return DeviceStatusBo(
            serialNumber=clientId, status=status, ip=ip, hostName=ip, timestamp=getNowDate()
        )
