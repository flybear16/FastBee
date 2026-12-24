"""io.netty.handler.codec.mqtt.MqttMessage and its typed subclasses (MqttConnectMessage,
MqttConnAckMessage, MqttPublishMessage, MqttPubAckMessage, MqttSubscribeMessage,
MqttSubAckMessage, MqttUnsubscribeMessage, MqttUnsubAckMessage; PUBREC/PUBREL/PUBCOMP and
DISCONNECT are plain MqttMessage), plus the io.netty.buffer.ByteBuf subset the broker's
handlers call.  netty reads a message through getters (fixedHeader(), variableHeader(),
payload()), so those stay methods here."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.codec.mqtt_errors import DecoderResult


class ByteBuf:
    """The io.netty.buffer.ByteBuf subset the broker reads on a PUBLISH payload: the bytes,
    how many there are, and the readings the handlers make of them."""

    def __init__(self, data: bytes = b"") -> None:
        self._data = bytes(data)
        self.readerIndex = 0

    def readableBytes(self) -> int:  # noqa: N802
        return len(self._data) - self.readerIndex

    def getBytes(self) -> bytes:  # noqa: N802
        return self._data[self.readerIndex :]

    def toString(self, encoding: str = "utf-8") -> str:  # noqa: N802
        return self.getBytes().decode(encoding, "replace")

    def retainedDuplicate(self) -> "ByteBuf":  # noqa: N802
        buf = ByteBuf(self.getBytes())
        buf.readerIndex = 0
        return buf

    def resetReaderIndex(self) -> None:  # noqa: N802
        self.readerIndex = 0

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ByteBuf) and self._data == other._data

    def __repr__(self) -> str:
        return f"ByteBuf({self._data!r})"


class MqttMessage:
    def __init__(
        self,
        fixedHeader: Any = None,  # noqa: N803
        variableHeader: Any = None,  # noqa: N803
        payload: Any = None,
        decoderResult: DecoderResult | None = None,  # noqa: N803
    ) -> None:
        self._fixedHeader = fixedHeader
        self._variableHeader = variableHeader
        self._payload = payload
        self._decoderResult = decoderResult if decoderResult is not None else DecoderResult.SUCCESS()

    def fixedHeader(self) -> Any:  # noqa: N802
        return self._fixedHeader

    def variableHeader(self) -> Any:  # noqa: N802
        return self._variableHeader

    def payload(self) -> Any:
        return self._payload

    def decoderResult(self) -> DecoderResult:  # noqa: N802
        return self._decoderResult

    def toString(self) -> str:  # noqa: N802
        return f"{type(self).__name__}({self._fixedHeader!r})"

    def __repr__(self) -> str:
        return self.toString()


class MqttPublishMessage(MqttMessage):
    """payload() is the message's ByteBuf content."""

    def payload(self) -> ByteBuf:
        return self._payload


class MqttConnectMessage(MqttMessage):
    pass


class MqttConnAckMessage(MqttMessage):
    pass


class MqttPubAckMessage(MqttMessage):
    pass


class MqttSubscribeMessage(MqttMessage):
    def __init__(self, fixedHeader: Any, variableHeader: Any, payload: Any) -> None:  # noqa: N803
        super().__init__(fixedHeader, _properties_header(variableHeader), payload)


class MqttSubAckMessage(MqttMessage):
    def __init__(self, fixedHeader: Any, variableHeader: Any, payload: Any) -> None:  # noqa: N803
        super().__init__(fixedHeader, _properties_header(variableHeader), payload)


class MqttUnsubscribeMessage(MqttMessage):
    def __init__(self, fixedHeader: Any, variableHeader: Any, payload: Any) -> None:  # noqa: N803
        super().__init__(fixedHeader, _properties_header(variableHeader), payload)


class MqttUnsubAckMessage(MqttMessage):
    def __init__(self, fixedHeader: Any, variableHeader: Any, payload: Any = None) -> None:  # noqa: N803
        super().__init__(fixedHeader, _properties_header(variableHeader), payload)


def _properties_header(variableHeader: Any) -> Any:  # noqa: N803
    """netty's legacy constructors wrap a plain MqttMessageIdVariableHeader into the
    properties variant with NO_PROPERTIES."""
    from fastbee.app.mqtt.codec.mqtt_properties import MqttProperties
    from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttMessageIdAndPropertiesVariableHeader

    if isinstance(variableHeader, MqttMessageIdAndPropertiesVariableHeader):
        return variableHeader
    return MqttMessageIdAndPropertiesVariableHeader(variableHeader.messageId, MqttProperties.NO_PROPERTIES)
