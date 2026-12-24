"""com.fastbee.mqtt.manager.MqttRemoteManager (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/MqttRemoteManager.java):
the broker-internal publishes: the device status of a connect or disconnect and the common
push.  ``enabled`` is the hardcoded true — the netty broker delivers into its own subscriber
maps; the else branch (the EMQX client) is the PubMqttClient seam."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message import ByteBuf
from fastbee.app.mqtt.codec.mqtt_message_factory import newMessage
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttPublishVariableHeader
from fastbee.web import container


class MqttRemoteManager:
    def __init__(self) -> None:
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")
        # /** true: 使用netty搭建的mqttBroker  false: 使用emq */
        self.enabled = True
        self.pubMqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")

    # /** 推送设备状态 */
    def pushDeviceStatus(self, productId: int, serialNumber: str, status: Any) -> None:  # noqa: N802, A002
        # 兼容emqx推送TCP客户端上线
        from fastbee.web.errors import NullPointerException

        device = self.deviceService.selectDeviceNoModel(serialNumber)
        if device is None:  # device.getIsShadow() on the null lookup
            raise NullPointerException(None)
        message = (
            '{"status":' + str(status.type)
            + ',"isShadow":' + str(device.isShadow)
            + ',"rssi":' + str(device.rssi) + "}"
        )
        from fastbee.app.common.enums.topic_type import TopicType

        topic = self.topicsUtils.buildTopic(device.productId, serialNumber, TopicType.STATUS_POST)
        if self.enabled:
            publishMessage = newMessage(
                MqttFixedHeader(MqttMessageType.PUBLISH, False, MqttQoS.AT_MOST_ONCE, False, 0),
                MqttPublishVariableHeader(topic, 0),
                ByteBuf(message.encode("utf-8")),
            )
            from fastbee.app.mqtt.manager.client_manager import ClientManager

            ClientManager.pubTopic(publishMessage)
        else:
            # emqx直接用客户端推送
            self.pubMqttClient.publish(1, False, topic, message)

    # /** 公共推送消息方法 */
    def pushCommon(self, bo: Any) -> None:  # noqa: N802
        # netty版本发送
        if self.enabled:
            publishMessage = newMessage(
                MqttFixedHeader(MqttMessageType.PUBLISH, False, MqttQoS.AT_MOST_ONCE, False, 0),
                MqttPublishVariableHeader(bo.topic, 0),
                ByteBuf(bo.message.encode("utf-8")),
            )
            from fastbee.app.mqtt.manager.client_manager import ClientManager

            ClientManager.pubTopic(publishMessage)
        else:
            self.pubMqttClient.publish(0, False, bo.topic, bo.message)
