"""io.netty.handler.codec.mqtt.MqttCodecUtil: the per-channel MQTT version and the fixed
header validations the decoder applies."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.codec.mqtt_constant import MIN_CLIENT_ID_LENGTH
from fastbee.app.mqtt.codec.mqtt_errors import DecoderException
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.codec.mqtt_version import MqttVersion

MQTT_VERSION_KEY = "NETTY_CODEC_MQTT_VERSION"
_TOPIC_WILDCARDS = ("#", "+")


def getMqttVersion(channel: Any) -> MqttVersion:  # noqa: N802
    """MqttCodecUtil.getMqttVersion(ctx): the channel's version, MQTT_3_1_1 where unset."""
    version = channel.attrs.get(MQTT_VERSION_KEY)
    if version is None:
        return MqttVersion.MQTT_3_1_1
    return version


def setMqttVersion(channel: Any, version: MqttVersion) -> None:  # noqa: N802
    channel.attrs[MQTT_VERSION_KEY] = version


def isValidPublishTopicName(topicName: str) -> bool:  # noqa: N802
    # publish topic name must not contain any wildcard
    for c in _TOPIC_WILDCARDS:
        if topicName.find(c) >= 0:
            return False
    return True


def isValidMessageId(messageId: int) -> bool:  # noqa: N802
    return messageId != 0


def isValidClientId(mqttVersion: MqttVersion, maxClientIdLength: int, clientId: str | None) -> bool:  # noqa: N802
    if mqttVersion == MqttVersion.MQTT_3_1:
        return (
            clientId is not None
            and len(clientId) >= MIN_CLIENT_ID_LENGTH
            and len(clientId) <= maxClientIdLength
        )
    if mqttVersion in (MqttVersion.MQTT_3_1_1, MqttVersion.MQTT_5):
        # In 3.1.3.1 Client Identifier of MQTT 3.1.1 and 5.0 specifications, The Server MAY allow
        # ClientId's that contain more than 23 encoded bytes. And, The Server MAY allow
        # zero-length ClientId.
        return clientId is not None
    raise ValueError(f"{mqttVersion} is unknown mqtt version")


def validateFixedHeader(channel: Any, mqttFixedHeader: MqttFixedHeader) -> MqttFixedHeader:  # noqa: N802
    messageType = mqttFixedHeader.messageType
    if messageType in ("PUBREL", "SUBSCRIBE", "UNSUBSCRIBE"):
        if mqttFixedHeader.qosLevel != MqttQoS.AT_LEAST_ONCE:
            raise DecoderException(f"{messageType} message must have QoS 1")
        return mqttFixedHeader
    if messageType == "AUTH":
        if getMqttVersion(channel) != MqttVersion.MQTT_5:
            raise DecoderException("AUTH message requires at least MQTT 5")
        return mqttFixedHeader
    return mqttFixedHeader


def resetUnusedFields(mqttFixedHeader: MqttFixedHeader) -> MqttFixedHeader:  # noqa: N802
    messageType = mqttFixedHeader.messageType
    if messageType in (
        "CONNECT",
        "CONNACK",
        "PUBACK",
        "PUBREC",
        "PUBCOMP",
        "SUBACK",
        "UNSUBACK",
        "PINGREQ",
        "PINGRESP",
        "DISCONNECT",
    ):
        if mqttFixedHeader.isDup or mqttFixedHeader.qosLevel != MqttQoS.AT_MOST_ONCE or mqttFixedHeader.isRetain:
            return MqttFixedHeader(
                mqttFixedHeader.messageType,
                False,
                MqttQoS.AT_MOST_ONCE,
                False,
                mqttFixedHeader.remainingLength,
            )
        return mqttFixedHeader
    if messageType in ("PUBREL", "SUBSCRIBE", "UNSUBSCRIBE"):
        if mqttFixedHeader.isRetain:
            return MqttFixedHeader(
                mqttFixedHeader.messageType,
                mqttFixedHeader.isDup,
                mqttFixedHeader.qosLevel,
                False,
                mqttFixedHeader.remainingLength,
            )
        return mqttFixedHeader
    return mqttFixedHeader
