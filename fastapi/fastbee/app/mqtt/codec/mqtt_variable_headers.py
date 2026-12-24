"""The variable header classes of io.netty.handler.codec.mqtt, one module each in netty:
MqttConnectVariableHeader, MqttConnAckVariableHeader, MqttMessageIdVariableHeader,
MqttPublishVariableHeader, MqttPubReplyMessageVariableHeader,
MqttReasonCodeAndPropertiesVariableHeader and MqttMessageIdAndPropertiesVariableHeader."""

from __future__ import annotations

from typing import Any


class MqttConnectVariableHeader:
    def __init__(
        self,
        name: str,
        version: int,
        hasUserName: bool,  # noqa: N803
        hasPassword: bool,  # noqa: N803
        willRetain: bool,  # noqa: N803
        willQos: int,  # noqa: N803
        willFlag: bool,  # noqa: N803
        cleanSession: bool,  # noqa: N803
        keepAliveTimeSeconds: int,  # noqa: N803
        properties: Any = None,
    ) -> None:
        self.name = name
        self.version = version
        self.hasUserName = hasUserName
        self.hasPassword = hasPassword
        self.willRetain = willRetain
        self.willQos = willQos
        self.willFlag = willFlag
        self.cleanSession = cleanSession
        self.keepAliveTimeSeconds = keepAliveTimeSeconds
        self.properties = properties


class MqttConnAckVariableHeader:
    def __init__(self, connectReturnCode: Any, sessionPresent: bool, properties: Any = None) -> None:  # noqa: N803
        self.connectReturnCode = connectReturnCode
        self.sessionPresent = sessionPresent
        self.properties = properties


class MqttMessageIdVariableHeader:
    REASON_CODE_OK = 0x00

    def __init__(self, messageId: int) -> None:
        self.messageId = messageId


# MqttMessageIdVariableHeader.from(messageId): `from` is a Python keyword, so the static
# factory is attached after the class body.
def _from(messageId: int) -> MqttMessageIdVariableHeader:
    return MqttMessageIdVariableHeader(messageId)


setattr(MqttMessageIdVariableHeader, "from", staticmethod(_from))


class MqttPublishVariableHeader:
    def __init__(self, topicName: str, packetId: int, properties: Any = None) -> None:  # noqa: N803
        self.topicName = topicName
        self.packetId = packetId
        self.properties = properties


class MqttPubReplyMessageVariableHeader:
    REASON_CODE_OK = 0x00

    def __init__(self, messageId: int, reasonCode: int, properties: Any = None) -> None:
        self.messageId = messageId
        self.reasonCode = reasonCode
        self.properties = properties


class MqttReasonCodeAndPropertiesVariableHeader:
    REASON_CODE_OK = 0x00

    def __init__(self, reasonCode: int, properties: Any = None) -> None:
        self.reasonCode = reasonCode
        self.properties = properties


class MqttMessageIdAndPropertiesVariableHeader(MqttMessageIdVariableHeader):
    def __init__(self, messageId: int, properties: Any = None) -> None:
        super().__init__(messageId)
        self.properties = properties
