"""io.netty.handler.codec.mqtt.MqttProperties: the MQTT 5 property bag the codec parses and
writes.  The embedded broker never builds one itself; it exists so a v5 CONNECT decodes."""

from __future__ import annotations


class MqttProperties:
    # MqttProperties.NO_PROPERTIES: the shared empty bag
    NO_PROPERTIES: "MqttProperties" = None  # noqa: N815

    def __init__(self) -> None:
        self._props: dict[int, MqttProperty] = {}

    def add(self, property: MqttProperty) -> None:  # noqa: A002
        if isinstance(property, UserProperties):
            existing = self._props.get(property.propertyId)
            if existing is None:
                self._props[property.propertyId] = UserProperties(list(property.value))
            else:
                existing.value.extend(property.value)
            return
        self._props[property.propertyId] = property

    def get(self, propertyId: int) -> MqttProperty | None:  # noqa: N803, A002
        return self._props.get(propertyId)

    def listAll(self) -> list[MqttProperty]:  # noqa: N802
        return list(self._props.values())

    def isEmpty(self) -> bool:  # noqa: N802
        return not self._props


class MqttProperty:
    def __init__(self, propertyId: int) -> None:  # noqa: N803
        self.propertyId = propertyId

    def __repr__(self) -> str:
        return f"MqttProperty({self.propertyId})"


class IntegerProperty(MqttProperty):
    def __init__(self, propertyId: int, value: int) -> None:  # noqa: N803
        super().__init__(propertyId)
        self.value = value


class StringProperty(MqttProperty):
    def __init__(self, propertyId: int, value: str | None) -> None:  # noqa: N803
        super().__init__(propertyId)
        self.value = value


class BinaryProperty(MqttProperty):
    def __init__(self, propertyId: int, value: bytes) -> None:  # noqa: N803
        super().__init__(propertyId)
        self.value = value


class StringPair:
    def __init__(self, key: str | None, value: str | None) -> None:
        self.key = key
        self.value = value


class UserProperties(MqttProperty):
    def __init__(self, value: list[StringPair]) -> None:  # noqa: N803
        super().__init__(0x26)
        self.value = value


class _NoProperties(MqttProperties):
    pass


MqttProperties.NO_PROPERTIES = _NoProperties()


class MqttPropertyType:
    """The MqttPropertyType enum entries the decoder and encoder switch on, with their ids."""

    PAYLOAD_FORMAT_INDICATOR = 0x01
    REQUEST_PROBLEM_INFORMATION = 0x17
    REQUEST_RESPONSE_INFORMATION = 0x19
    MAXIMUM_QOS = 0x24
    RETAIN_AVAILABLE = 0x25
    WILDCARD_SUBSCRIPTION_AVAILABLE = 0x28
    SUBSCRIPTION_IDENTIFIER_AVAILABLE = 0x2A
    SHARED_SUBSCRIPTION_AVAILABLE = 0x2E
    SERVER_KEEP_ALIVE = 0x13
    RECEIVE_MAXIMUM = 0x21
    TOPIC_ALIAS_MAXIMUM = 0x22
    TOPIC_ALIAS = 0x23
    PUBLICATION_EXPIRY_INTERVAL = 0x02
    SESSION_EXPIRY_INTERVAL = 0x11
    WILL_DELAY_INTERVAL = 0x18
    MAXIMUM_PACKET_SIZE = 0x27
    SUBSCRIPTION_IDENTIFIER = 0x0B
    CONTENT_TYPE = 0x03
    RESPONSE_TOPIC = 0x08
    ASSIGNED_CLIENT_IDENTIFIER = 0x12
    AUTHENTICATION_METHOD = 0x15
    RESPONSE_INFORMATION = 0x1A
    SERVER_REFERENCE = 0x1C
    REASON_STRING = 0x1F
    USER_PROPERTY = 0x26
    CORRELATION_DATA = 0x09
    AUTHENTICATION_DATA = 0x16


def propertyTypeOf(propertyId: int) -> str | None:  # noqa: N802
    """MqttPropertyType.valueOf(id): the enum entry's name, or None where netty throws
    DecoderException("Unknown property type")."""
    _names = {
        0x01: "PAYLOAD_FORMAT_INDICATOR",
        0x17: "REQUEST_PROBLEM_INFORMATION",
        0x19: "REQUEST_RESPONSE_INFORMATION",
        0x24: "MAXIMUM_QOS",
        0x25: "RETAIN_AVAILABLE",
        0x28: "WILDCARD_SUBSCRIPTION_AVAILABLE",
        0x2A: "SUBSCRIPTION_IDENTIFIER_AVAILABLE",
        0x2E: "SHARED_SUBSCRIPTION_AVAILABLE",
        0x13: "SERVER_KEEP_ALIVE",
        0x21: "RECEIVE_MAXIMUM",
        0x22: "TOPIC_ALIAS_MAXIMUM",
        0x23: "TOPIC_ALIAS",
        0x02: "PUBLICATION_EXPIRY_INTERVAL",
        0x11: "SESSION_EXPIRY_INTERVAL",
        0x18: "WILL_DELAY_INTERVAL",
        0x27: "MAXIMUM_PACKET_SIZE",
        0x0B: "SUBSCRIPTION_IDENTIFIER",
        0x03: "CONTENT_TYPE",
        0x08: "RESPONSE_TOPIC",
        0x12: "ASSIGNED_CLIENT_IDENTIFIER",
        0x15: "AUTHENTICATION_METHOD",
        0x1A: "RESPONSE_INFORMATION",
        0x1C: "SERVER_REFERENCE",
        0x1F: "REASON_STRING",
        0x26: "USER_PROPERTY",
        0x09: "CORRELATION_DATA",
        0x16: "AUTHENTICATION_DATA",
    }
    return _names.get(propertyId)
