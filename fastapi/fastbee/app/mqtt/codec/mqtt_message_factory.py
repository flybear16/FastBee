"""io.netty.handler.codec.mqtt.MqttMessageFactory: the message class for a packet type, and
the invalid message a failed decode answers with."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.codec.mqtt_errors import DecoderResult
from fastbee.app.mqtt.codec.mqtt_message import (
    MqttConnAckMessage,
    MqttConnectMessage,
    MqttMessage,
    MqttPubAckMessage,
    MqttPublishMessage,
    MqttSubAckMessage,
    MqttSubscribeMessage,
    MqttUnsubAckMessage,
    MqttUnsubscribeMessage,
)
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType


def newMessage(fixedHeader: Any, variableHeader: Any, payload: Any) -> Any:  # noqa: N802
    """MqttMessageFactory.newMessage: the typed message of the fixed header's type."""
    messageType = fixedHeader.messageType
    if messageType == MqttMessageType.CONNECT:
        return MqttConnectMessage(fixedHeader, variableHeader, payload)
    if messageType == MqttMessageType.CONNACK:
        return MqttConnAckMessage(fixedHeader, variableHeader)
    if messageType == MqttMessageType.SUBSCRIBE:
        return MqttSubscribeMessage(fixedHeader, variableHeader, payload)
    if messageType == MqttMessageType.SUBACK:
        return MqttSubAckMessage(fixedHeader, variableHeader, payload)
    if messageType == MqttMessageType.UNSUBACK:
        return MqttUnsubAckMessage(fixedHeader, variableHeader, payload)
    if messageType == MqttMessageType.UNSUBSCRIBE:
        return MqttUnsubscribeMessage(fixedHeader, variableHeader, payload)
    if messageType == MqttMessageType.PUBLISH:
        return MqttPublishMessage(fixedHeader, variableHeader, payload)
    if messageType == MqttMessageType.PUBACK:
        return MqttPubAckMessage(fixedHeader, variableHeader)
    if messageType in (
        MqttMessageType.PUBREC,
        MqttMessageType.PUBREL,
        MqttMessageType.PUBCOMP,
        MqttMessageType.DISCONNECT,
        MqttMessageType.AUTH,
    ):
        return MqttMessage(fixedHeader, variableHeader)
    if messageType in (MqttMessageType.PINGREQ, MqttMessageType.PINGRESP):
        return MqttMessage(fixedHeader)
    raise ValueError(f"unknown message type: {messageType}")


def newInvalidMessage(
    fixedHeader: Any = None, variableHeader: Any = None, cause: Exception | None = None
) -> MqttMessage:  # noqa: N802
    """MqttMessageFactory.newInvalidMessage: a plain message carrying the failure."""
    return MqttMessage(fixedHeader, variableHeader, None, DecoderResult.failure(cause))
