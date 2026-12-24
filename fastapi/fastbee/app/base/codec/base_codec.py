"""The com.fastbee.base.codec classes (Delimiter.java, LengthField.java, MessageDecoder.java,
MessageEncoder.java) — the framing helpers of the generic TCP/UDP transports, one module here.
Only the NettyConfig of a TCP or UDP server reads them, and no such server starts; the MQTT
codec has its own module under fastbee/app/mqtt/codec."""

from __future__ import annotations

from typing import Any


class Delimiter:
    """分隔符报文处理器 处理分割符报文，tcp粘包处理."""

    def __init__(self, value: bytes, strip: bool = True) -> None:
        self.value = value
        self.strip = strip

    def getValue(self) -> bytes:  # noqa: N802
        return self.value

    def isStrip(self) -> bool:  # noqa: N802
        return self.strip


class LengthField:
    """固定长度报文处理器 处理固定长度报文，tcp粘包处理."""

    def __init__(
        self,
        prefix: bytes,
        maxFrameLength: int,  # noqa: N803
        lengthFieldOffset: int,  # noqa: N803
        lengthFieldLength: int,  # noqa: N803
        lengthAdjustment: int = 0,  # noqa: N803
        initialBytesToStrip: int = 0,  # noqa: N803
    ) -> None:
        if maxFrameLength <= 0:
            raise ValueError("maxFrameLength_LengthField: 0")  # checkPositive
        if lengthFieldOffset < 0:
            raise ValueError("lengthFieldOffset: -1")  # checkPositiveOrZero
        if initialBytesToStrip < 0:
            raise ValueError("initialBytesToStrip: -1")
        if lengthFieldOffset > maxFrameLength - lengthFieldLength:
            raise ValueError(
                f"maxFrameLength_LengthField ({maxFrameLength}) must be equal to or greater than "
                f"lengthFieldOffset ({lengthFieldOffset}) + lengthFieldLength ({lengthFieldLength})."
            )
        self.prefix = prefix
        self.lengthFieldMaxFrameLength = maxFrameLength
        self.lengthFieldOffset = lengthFieldOffset
        self.lengthFieldLength = lengthFieldLength
        self.lengthAdjustment = lengthAdjustment
        self.lengthFieldEndOffset = lengthFieldOffset + lengthFieldLength
        self.initialBytesToStrip = initialBytesToStrip

    def getPrefix(self) -> bytes:  # noqa: N802
        return self.prefix

    def getLengthFieldMaxFrameLength(self) -> int:  # noqa: N802
        return self.lengthFieldMaxFrameLength

    def getLengthFieldOffset(self) -> int:  # noqa: N802
        return self.lengthFieldOffset

    def getLengthFieldLength(self) -> int:  # noqa: N802
        return self.lengthFieldLength

    def getLengthFieldEndOffset(self) -> int:  # noqa: N802
        return self.lengthFieldEndOffset

    def getLengthAdjustment(self) -> int:  # noqa: N802
        return self.lengthAdjustment

    def getInitialBytesToStrip(self) -> int:  # noqa: N802
        return self.initialBytesToStrip


class MessageDecoder:
    """基础消息解码类: TCP3.进站消息解码方法.  An interface; a transport's decoder subclasses it
    and implements decode(buf, clientId)."""

    def decode(self, buf: Any, clientId: str):  # noqa: N802, A002
        raise NotImplementedError


class MessageEncoder:
    """基础消息编码类.  An interface; a transport's encoder subclasses it and implements
    encode(message, clientId)."""

    def encode(self, message: Any, clientId: str) -> Any:  # noqa: N802, A002
        raise NotImplementedError
