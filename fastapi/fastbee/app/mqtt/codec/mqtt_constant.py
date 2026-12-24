"""io.netty.handler.codec.mqtt.MqttConstant: the codec limits."""

from __future__ import annotations

# Default max bytes in message
DEFAULT_MAX_BYTES_IN_MESSAGE = 8092
# min client id length
MIN_CLIENT_ID_LENGTH = 1
# Default max client id length, In the mqtt3.1 protocol,
# the default maximum Client Identifier length is 23
DEFAULT_MAX_CLIENT_ID_LENGTH = 23
