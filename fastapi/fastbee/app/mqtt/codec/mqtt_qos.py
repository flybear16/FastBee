"""io.netty.handler.codec.mqtt.MqttQoS: the QoS levels; 0x80 is the FAILURE pseudo level."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

_VALUES = {
    "AT_MOST_ONCE": 0,
    "AT_LEAST_ONCE": 1,
    "EXACTLY_ONCE": 2,
    "FAILURE": 0x80,
}


class MqttQoS(JavaEnum):
    __java_name__ = "io.netty.handler.codec.mqtt.MqttQoS"
    __constants__ = tuple(_VALUES)

    @property
    def value(self) -> int:  # noqa: A003
        return _VALUES[str(self)]


MqttQoS.__constants__ = tuple(_VALUES)
for _name in _VALUES:
    setattr(MqttQoS, _name, MqttQoS(_name))

_QOS_OF = {number: getattr(MqttQoS, name) for name, number in _VALUES.items()}


def valueOf(value: int) -> MqttQoS:  # noqa: N802
    """MqttQoS.valueOf(int): anything but 0, 1, 2 and 0x80 raises IllegalArgumentException."""
    try:
        return _QOS_OF[value]
    except KeyError:
        raise ValueError(f"invalid QoS: {value}") from None
