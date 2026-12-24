"""com.fastbee.mqtt.model.ClientMessage's two static factories.  The generated bean
(``client_message.py``, written by tools/gen_domain.py) holds the fields only: a static method
is code, so it lives here, beside the class."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.model.client_message import ClientMessage


def of(first: Any, second: Any, third: Any, fourth: Any) -> ClientMessage:
    """``ClientMessage.of(MqttQoS qos, String topicName, boolean retain, byte[] payload)`` and
    ``ClientMessage.of(String clientId, MqttQoS qos, String topicName, boolean retain)``: the
    overloads of one name, told apart by what the first argument is (a MqttQoS or a client id)."""
    message = ClientMessage()
    if isinstance(second, str):  # (qos, topicName, retain, payload)
        message.qos = first
        message.topicName = second
        message.retain = third
        message.payload = fourth
    else:  # (clientId, qos, topicName, retain)
        message.clientId = first
        message.qos = second
        message.topicName = third
        message.retain = fourth
    return message
