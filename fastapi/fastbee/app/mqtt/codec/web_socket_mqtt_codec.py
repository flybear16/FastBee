"""com.fastbee.mqtt.codec.WebSocketMqttCodec (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/codec/WebSocketMqttCodec.java):
ws协议与MQTT协议编码转换.  The websockets library owns the frame layer; the codec is the two
directions between a binary frame and the MQTT bytes."""

from __future__ import annotations


class WebSocketMqttCodec:

    def encode(self, byteBuf: bytes) -> bytes:  # noqa: N802, A002
        """encode(ctx, ByteBuf, out): the MQTT bytes become one binary WebSocket frame."""
        return byteBuf

    def decode(self, binaryWebSocketFrame: bytes | str) -> bytes:  # noqa: N802, A002
        """decode(ctx, BinaryWebSocketFrame, out): the frame's content becomes the MQTT bytes."""
        if isinstance(binaryWebSocketFrame, str):
            return binaryWebSocketFrame.encode("utf-8")
        return binaryWebSocketFrame
