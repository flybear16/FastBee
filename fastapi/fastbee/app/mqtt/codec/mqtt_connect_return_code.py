"""io.netty.handler.codec.mqtt.MqttConnectReturnCode: the CONNACK return codes, the v3 byte
values and the v5 reason codes of netty."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

# (byteValue,) of each constant, in declaration order
_VALUES = {
    "CONNECTION_ACCEPTED": 0x00,
    # MQTT 3 codes
    "CONNECTION_REFUSED_UNACCEPTABLE_PROTOCOL_VERSION": 0x01,
    "CONNECTION_REFUSED_IDENTIFIER_REJECTED": 0x02,
    "CONNECTION_REFUSED_SERVER_UNAVAILABLE": 0x03,
    "CONNECTION_REFUSED_BAD_USER_NAME_OR_PASSWORD": 0x04,
    "CONNECTION_REFUSED_NOT_AUTHORIZED": 0x05,
    # MQTT 5 codes
    "CONNECTION_REFUSED_UNSPECIFIED_ERROR": 0x80,
    "CONNECTION_REFUSED_MALFORMED_PACKET": 0x81,
    "CONNECTION_REFUSED_PROTOCOL_ERROR": 0x82,
    "CONNECTION_REFUSED_IMPLEMENTATION_SPECIFIC": 0x83,
    "CONNECTION_REFUSED_UNSUPPORTED_PROTOCOL_VERSION": 0x84,
    "CONNECTION_REFUSED_CLIENT_IDENTIFIER_NOT_VALID": 0x85,
    "CONNECTION_REFUSED_BAD_USERNAME_OR_PASSWORD": 0x86,
    "CONNECTION_REFUSED_NOT_AUTHORIZED_5": 0x87,
    "CONNECTION_REFUSED_SERVER_UNAVAILABLE_5": 0x88,
    "CONNECTION_REFUSED_SERVER_BUSY": 0x89,
    "CONNECTION_REFUSED_BANNED": 0x8A,
    "CONNECTION_REFUSED_BAD_AUTHENTICATION_METHOD": 0x8C,
    "CONNECTION_REFUSED_TOPIC_NAME_INVALID": 0x90,
    "CONNECTION_REFUSED_PACKET_TOO_LARGE": 0x95,
}


class MqttConnectReturnCode(JavaEnum):
    __java_name__ = "io.netty.handler.codec.mqtt.MqttConnectReturnCode"
    __constants__ = tuple(_VALUES)

    @property
    def byteValue(self) -> int:  # noqa: N802
        return _VALUES[str(self)]


MqttConnectReturnCode.__constants__ = tuple(_VALUES)
for _name in _VALUES:
    setattr(MqttConnectReturnCode, _name, MqttConnectReturnCode(_name))

_CODE_OF = {value: getattr(MqttConnectReturnCode, name) for name, value in _VALUES.items()}


def valueOf(returnCode: int) -> MqttConnectReturnCode | None:  # noqa: N802
    """MqttConnectReturnCode.valueOf(byte): null where netty's array lookup answers null."""
    return _CODE_OF.get(returnCode)
