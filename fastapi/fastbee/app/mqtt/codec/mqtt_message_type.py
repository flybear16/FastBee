"""io.netty.handler.codec.mqtt.MqttMessageType: the 15 MQTT control packet types."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

_VALUES = {
    "CONNECT": 1,
    "CONNACK": 2,
    "PUBLISH": 3,
    "PUBACK": 4,
    "PUBREC": 5,
    "PUBREL": 6,
    "PUBCOMP": 7,
    "SUBSCRIBE": 8,
    "SUBACK": 9,
    "UNSUBSCRIBE": 10,
    "UNSUBACK": 11,
    "PINGREQ": 12,
    "PINGRESP": 13,
    "DISCONNECT": 14,
    "AUTH": 15,
}


class MqttMessageType(JavaEnum):
    __java_name__ = "io.netty.handler.codec.mqtt.MqttMessageType"
    __constants__ = tuple(_VALUES)

    @property
    def value(self) -> int:  # noqa: A003
        return _VALUES[str(self)]


MqttMessageType.__constants__ = tuple(_VALUES)
for _name in _VALUES:
    setattr(MqttMessageType, _name, MqttMessageType(_name))

_VALUES_OF = {number: getattr(MqttMessageType, name) for name, number in _VALUES.items()}


def valueOf(type_: int) -> MqttMessageType:  # noqa: N802
    """MqttMessageType.valueOf(int): type 0 or past AUTH raises IllegalArgumentException."""
    if type_ <= 0 or type_ >= len(_VALUES) + 1:
        raise ValueError(f"unknown message type: {type_}")
    return _VALUES_OF[type_]
