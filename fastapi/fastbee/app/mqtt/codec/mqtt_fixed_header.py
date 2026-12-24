"""io.netty.handler.codec.mqtt.MqttFixedHeader: the type, flags and remaining length every
packet starts with."""

from __future__ import annotations

from typing import Any


class MqttFixedHeader:
    def __init__(
        self,
        messageType: Any,  # noqa: N803
        isDup: bool,  # noqa: N803
        qosLevel: Any,  # noqa: N803
        isRetain: bool,  # noqa: N803
        remainingLength: int,  # noqa: N803
    ) -> None:
        self.messageType = messageType
        self.isDup = isDup
        self.qosLevel = qosLevel
        self.isRetain = isRetain
        self.remainingLength = remainingLength

    def __repr__(self) -> str:
        return (
            f"MqttFixedHeader[{self.messageType}, dup={self.isDup}, qos={self.qosLevel}, "
            f"retain={self.isRetain}, remainingLength={self.remainingLength}]"
        )

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, MqttFixedHeader)
            and str(self.messageType) == str(other.messageType)
            and self.isDup == other.isDup
            and str(self.qosLevel) == str(other.qosLevel)
            and self.isRetain == other.isRetain
            and self.remainingLength == other.remainingLength
        )
