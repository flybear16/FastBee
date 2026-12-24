"""io.netty.handler.codec.mqtt.MqttDecoder, ported from netty 4.1.92 (the version Spring Boot
2.5.15 pins): bytes in, MqttMessage objects out — a refused packet comes out as a message whose
decoderResult isFailure carries the cause, and the decoder discards everything after it
(state BAD_MESSAGE), exactly as netty's ReplayingDecoder does here.

The limits and the exception texts are netty's.  The broker constructs the TCP pipeline with
``MqttDecoder(1024 * 1024 * 2)`` and the WebSocket pipeline with the default constructor
(8092 bytes, 23 client id)."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.codec.mqtt_codec_util import (
    getMqttVersion,
    isValidClientId,
    isValidMessageId,
    isValidPublishTopicName,
    resetUnusedFields,
    setMqttVersion,
    validateFixedHeader,
)
from fastbee.app.mqtt.codec.mqtt_connect_return_code import valueOf as return_code_of
from fastbee.app.mqtt.codec.mqtt_constant import DEFAULT_MAX_BYTES_IN_MESSAGE, DEFAULT_MAX_CLIENT_ID_LENGTH
from fastbee.app.mqtt.codec.mqtt_errors import (
    DecoderException,
    MqttIdentifierRejectedException,
    TooLongFrameException,
)
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message import ByteBuf, MqttMessage
from fastbee.app.mqtt.codec.mqtt_message_factory import newInvalidMessage, newMessage
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_message_type import valueOf as message_type_of
from fastbee.app.mqtt.codec.mqtt_payloads import (
    MqttConnectPayload,
    MqttSubAckPayload,
    MqttSubscribePayload,
    MqttSubscriptionOption,
    MqttTopicSubscription,
    MqttUnsubAckPayload,
    MqttUnsubscribePayload,
)
from fastbee.app.mqtt.codec.mqtt_properties import (
    BinaryProperty,
    IntegerProperty,
    MqttProperties,
    StringPair,
    StringProperty,
    UserProperties,
    propertyTypeOf,
)
from fastbee.app.mqtt.codec.mqtt_qos import valueOf as qos_of
from fastbee.app.mqtt.codec.mqtt_variable_headers import (
    MqttConnAckVariableHeader,
    MqttConnectVariableHeader,
    MqttMessageIdAndPropertiesVariableHeader,
    MqttPublishVariableHeader,
    MqttPubReplyMessageVariableHeader,
    MqttReasonCodeAndPropertiesVariableHeader,
)
from fastbee.app.mqtt.codec.mqtt_version import MqttVersion, fromProtocolNameAndLevel


class Result:
    """netty's private Result: a decoded value and how many bytes it consumed."""

    def __init__(self, value: Any, numberOfBytesConsumed: int) -> None:
        self.value = value
        self.numberOfBytesConsumed = numberOfBytesConsumed


class MqttDecoder:
    """States of the decoder.  We start at READ_FIXED_HEADER, followed by READ_VARIABLE_HEADER
    and finally READ_PAYLOAD."""

    READ_FIXED_HEADER = "READ_FIXED_HEADER"  # noqa: N815
    READ_VARIABLE_HEADER = "READ_VARIABLE_HEADER"  # noqa: N815
    READ_PAYLOAD = "READ_PAYLOAD"  # noqa: N815
    BAD_MESSAGE = "BAD_MESSAGE"  # noqa: N815

    def __init__(self, maxBytesInMessage: int = DEFAULT_MAX_BYTES_IN_MESSAGE, maxClientIdLength: int = DEFAULT_MAX_CLIENT_ID_LENGTH) -> None:
        if maxBytesInMessage <= 0:
            raise ValueError("maxBytesInMessage: 0")  # ObjectUtil.checkPositive
        if maxClientIdLength <= 0:
            raise ValueError("maxClientIdLength: 0")
        self.state = MqttDecoder.READ_FIXED_HEADER
        self.mqttFixedHeader: MqttFixedHeader | None = None  # noqa: N806
        self.variableHeader: Any = None  # noqa: N806
        self.bytesRemainingInVariablePart = 0  # noqa: N806
        self.maxBytesInMessage = maxBytesInMessage  # noqa: N806
        self.maxClientIdLength = maxClientIdLength  # noqa: N806
        self._buffer = bytearray()
        self._consumed = 0  # the checkpoint: bytes of the buffer the finished phases ate
        self._bad_message = False

    # ---------------------------------------------------------------- the ReplayingDecoder

    def feed(self, channel: Any, data: bytes) -> list[MqttMessage]:
        """decode(ctx, buffer, out) of one read event: hand the bytes over and collect every
        message that became complete.  A state of BAD_MESSAGE keeps discarding until
        disconnection."""
        out: list[MqttMessage] = []
        if self._bad_message:
            self._buffer.clear()
            return out
        self._buffer.extend(data)
        while True:
            cursor = _Cursor(self._buffer)
            cursor.position = self._consumed  # replaying resumes at the checkpoint
            message, done = self._decode(channel, cursor)
            if not done:
                break  # Signal.REPLAY: not enough bytes yet, wait for the next read
            del self._buffer[: cursor.position]
            self._consumed = 0
            if message is not None:
                out.append(message)
            if self._bad_message:
                self._buffer.clear()
                break
            if message is None:
                break
        return out

    def _decode(self, channel: Any, cursor: "_Cursor") -> tuple[MqttMessage | None, bool]:
        if self.state == MqttDecoder.READ_FIXED_HEADER:
            try:
                self.mqttFixedHeader = self._decode_fixed_header(channel, cursor)
                self.bytesRemainingInVariablePart = self.mqttFixedHeader.remainingLength
                self._consumed = cursor.position  # checkpoint
                self.state = MqttDecoder.READ_VARIABLE_HEADER  # then fall through
            except _Replay:
                return None, False
            except Exception as cause:  # noqa: BLE001
                return self._invalid(cause), True

        if self.state == MqttDecoder.READ_VARIABLE_HEADER:
            try:
                decodedVariableHeader = self._decode_variable_header(channel, cursor, self.mqttFixedHeader)
                self.variableHeader = decodedVariableHeader.value
                if self.bytesRemainingInVariablePart > self.maxBytesInMessage:
                    cursor.discard_rest()
                    raise TooLongFrameException(
                        f"too large message: {self.bytesRemainingInVariablePart} bytes"
                    )
                self.bytesRemainingInVariablePart -= decodedVariableHeader.numberOfBytesConsumed
                self._consumed = cursor.position  # checkpoint
                self.state = MqttDecoder.READ_PAYLOAD  # then fall through
            except _Replay:
                return None, False
            except Exception as cause:  # noqa: BLE001
                return self._invalid(cause), True

        if self.state == MqttDecoder.READ_PAYLOAD:
            try:
                decodedPayload = self._decode_payload(
                    channel,
                    cursor,
                    self.mqttFixedHeader.messageType,
                    self.bytesRemainingInVariablePart,
                    self.variableHeader,
                )
                self.bytesRemainingInVariablePart -= decodedPayload.numberOfBytesConsumed
                if self.bytesRemainingInVariablePart != 0:
                    raise DecoderException(
                        "non-zero remaining payload bytes: "
                        f"{self.bytesRemainingInVariablePart} ({self.mqttFixedHeader.messageType})"
                    )
                self.state = MqttDecoder.READ_FIXED_HEADER
                message = newMessage(self.mqttFixedHeader, self.variableHeader, decodedPayload.value)
                self.mqttFixedHeader = None
                self.variableHeader = None
                return message, True
            except _Replay:
                return None, False
            except Exception as cause:  # noqa: BLE001
                return self._invalid(cause), True

        if self.state == MqttDecoder.BAD_MESSAGE:
            # Keep discarding until disconnection.
            cursor.discard_rest()
            self._bad_message = True
            return None, True
        raise SystemError("shouldn't reach here")  # netty throws Error()

    def _invalid(self, cause: Exception) -> MqttMessage:
        """invalidMessage(cause): checkpoint(BAD_MESSAGE) and a message carrying the failure.
        Everything buffered is discarded from here on, as netty's next decode() round does."""
        self.state = MqttDecoder.BAD_MESSAGE
        self._bad_message = True
        return newInvalidMessage(self.mqttFixedHeader, self.variableHeader, cause)

    # ---------------------------------------------------------------- fixed header

    def _decode_fixed_header(self, channel: Any, cursor: "_Cursor") -> MqttFixedHeader:
        """Decodes the fixed header. It's one byte for the flags and then variable bytes for
        the remaining length."""
        b1 = cursor.read_unsigned_byte()

        messageType = message_type_of(b1 >> 4)
        dupFlag = (b1 & 0x08) == 0x08
        qosLevel = (b1 & 0x06) >> 1
        retain = (b1 & 0x01) != 0

        if messageType == MqttMessageType.PUBLISH:
            if qosLevel == 3:
                raise DecoderException(f"Illegal QOS Level in fixed header of PUBLISH message ({qosLevel})")
        elif messageType in (MqttMessageType.PUBREL, MqttMessageType.SUBSCRIBE, MqttMessageType.UNSUBSCRIBE):
            if dupFlag:
                raise DecoderException(f"Illegal BIT 3 in fixed header of {messageType} message, must be 0, found 1")
            if qosLevel != 1:
                raise DecoderException(
                    f"Illegal QOS Level in fixed header of {messageType} message, must be 1, found {qosLevel}"
                )
            if retain:
                raise DecoderException(f"Illegal BIT 0 in fixed header of {messageType} message, must be 0, found 1")
        elif str(messageType) in (
            "AUTH",
            "CONNACK",
            "CONNECT",
            "DISCONNECT",
            "PINGREQ",
            "PINGRESP",
            "PUBACK",
            "PUBCOMP",
            "PUBREC",
            "SUBACK",
            "UNSUBACK",
        ):
            if dupFlag:
                raise DecoderException(f"Illegal BIT 3 in fixed header of {messageType} message, must be 0, found 1")
            if qosLevel != 0:
                raise DecoderException(f"Illegal BIT 2 or 1 in fixed header of {messageType} message, must be 0, found {qosLevel}")
            if retain:
                raise DecoderException(f"Illegal BIT 0 in fixed header of {messageType} message, must be 0, found 1")
        else:
            raise DecoderException("Unknown message type, do not know how to validate fixed header")

        remainingLength = 0
        multiplier = 1
        digit = 0
        loops = 0
        while True:
            digit = cursor.read_unsigned_byte()
            remainingLength += (digit & 127) * multiplier
            multiplier *= 128
            loops += 1
            if not ((digit & 128) != 0 and loops < 4):
                break

        # MQTT protocol limits Remaining Length to 4 bytes
        if loops == 4 and (digit & 128) != 0:
            raise DecoderException(f"remaining length exceeds 4 digits ({messageType})")
        decodedFixedHeader = MqttFixedHeader(messageType, dupFlag, qos_of(qosLevel), retain, remainingLength)
        return validateFixedHeader(channel, resetUnusedFields(decodedFixedHeader))

    # ---------------------------------------------------------------- variable header

    def _decode_variable_header(self, channel: Any, cursor: "_Cursor", mqttFixedHeader: MqttFixedHeader) -> Result:
        messageType = mqttFixedHeader.messageType
        if messageType == MqttMessageType.CONNECT:
            return self._decode_connection_variable_header(channel, cursor)
        if messageType == MqttMessageType.CONNACK:
            return self._decode_conn_ack_variable_header(channel, cursor)
        if messageType in (MqttMessageType.UNSUBSCRIBE, MqttMessageType.SUBSCRIBE, MqttMessageType.SUBACK, MqttMessageType.UNSUBACK):
            return self._decode_message_id_and_properties_variable_header(channel, cursor)
        if messageType in (MqttMessageType.PUBACK, MqttMessageType.PUBREC, MqttMessageType.PUBCOMP, MqttMessageType.PUBREL):
            return self._decode_pub_reply_message(cursor)
        if messageType == MqttMessageType.PUBLISH:
            return self._decode_publish_variable_header(channel, cursor, mqttFixedHeader)
        if messageType in (MqttMessageType.DISCONNECT, MqttMessageType.AUTH):
            return self._decode_reason_code_and_properties_variable_header(cursor)
        if messageType in (MqttMessageType.PINGREQ, MqttMessageType.PINGRESP):
            # Empty variable header
            return Result(None, 0)
        # shouldn't reach here
        raise DecoderException(f"Unknown message type: {mqttFixedHeader.messageType}")

    def _decode_connection_variable_header(self, channel: Any, cursor: "_Cursor") -> Result:
        protoString = _decode_string(cursor)
        numberOfBytesConsumed = protoString.numberOfBytesConsumed

        protocolLevel = cursor.read_byte()
        numberOfBytesConsumed += 1

        version = fromProtocolNameAndLevel(protoString.value, protocolLevel)
        setMqttVersion(channel, version)

        b1 = cursor.read_unsigned_byte()
        numberOfBytesConsumed += 1

        keepAlive = _decode_msb_lsb(cursor)  # noqa: N806
        numberOfBytesConsumed += 2

        hasUserName = (b1 & 0x80) == 0x80  # noqa: N806
        hasPassword = (b1 & 0x40) == 0x40  # noqa: N806
        willRetain = (b1 & 0x20) == 0x20  # noqa: N806
        willQos = (b1 & 0x18) >> 3  # noqa: N806
        willFlag = (b1 & 0x04) == 0x04  # noqa: N806
        cleanSession = (b1 & 0x02) == 0x02  # noqa: N806
        if version in (MqttVersion.MQTT_3_1_1, MqttVersion.MQTT_5):
            zeroReservedFlag = (b1 & 0x01) == 0x0
            if not zeroReservedFlag:
                # MQTT v3.1.1: The Server MUST validate that the reserved flag in the CONNECT
                # Control Packet is set to zero and disconnect the Client if it is not zero.
                raise DecoderException("non-zero reserved flag")

        properties = None
        if version == MqttVersion.MQTT_5:
            propertiesResult = _decode_properties(cursor)
            properties = propertiesResult.value
            numberOfBytesConsumed += propertiesResult.numberOfBytesConsumed
        else:
            properties = MqttProperties.NO_PROPERTIES

        mqttConnectVariableHeader = MqttConnectVariableHeader(
            version.protocolName,
            version.protocolLevel,
            hasUserName,
            hasPassword,
            willRetain,
            willQos,
            willFlag,
            cleanSession,
            keepAlive,
            properties,
        )
        return Result(mqttConnectVariableHeader, numberOfBytesConsumed)

    def _decode_conn_ack_variable_header(self, channel: Any, cursor: "_Cursor") -> Result:
        mqttVersion = getMqttVersion(channel)
        sessionPresent = (cursor.read_unsigned_byte() & 0x01) == 0x01  # noqa: N806
        returnCode = cursor.read_byte()  # noqa: N806
        numberOfBytesConsumed = 2

        properties = None
        if mqttVersion == MqttVersion.MQTT_5:
            propertiesResult = _decode_properties(cursor)
            properties = propertiesResult.value
            numberOfBytesConsumed += propertiesResult.numberOfBytesConsumed
        else:
            properties = MqttProperties.NO_PROPERTIES

        mqttConnAckVariableHeader = MqttConnAckVariableHeader(return_code_of(returnCode), sessionPresent, properties)
        return Result(mqttConnAckVariableHeader, numberOfBytesConsumed)

    def _decode_message_id_and_properties_variable_header(self, channel: Any, cursor: "_Cursor") -> Result:
        mqttVersion = getMqttVersion(channel)
        packetId = _decode_message_id(cursor)

        mqttVariableHeader = None
        mqtt5Consumed = 0

        if mqttVersion == MqttVersion.MQTT_5:
            properties = _decode_properties(cursor)
            mqttVariableHeader = MqttMessageIdAndPropertiesVariableHeader(packetId, properties.value)
            mqtt5Consumed = properties.numberOfBytesConsumed
        else:
            mqttVariableHeader = MqttMessageIdAndPropertiesVariableHeader(packetId, MqttProperties.NO_PROPERTIES)
            mqtt5Consumed = 0

        return Result(mqttVariableHeader, 2 + mqtt5Consumed)

    def _decode_pub_reply_message(self, cursor: "_Cursor") -> Result:
        packetId = _decode_message_id(cursor)

        mqttPubAckVariableHeader = None
        packetIdNumberOfBytesConsumed = 2  # noqa: N806
        if self.bytesRemainingInVariablePart > 3:
            reasonCode = cursor.read_byte()
            properties = _decode_properties(cursor)
            mqttPubAckVariableHeader = MqttPubReplyMessageVariableHeader(
                packetId, reasonCode, properties.value
            )
            consumed = packetIdNumberOfBytesConsumed + 1 + properties.numberOfBytesConsumed
        elif self.bytesRemainingInVariablePart > 2:
            reasonCode = cursor.read_byte()
            mqttPubAckVariableHeader = MqttPubReplyMessageVariableHeader(
                packetId, reasonCode, MqttProperties.NO_PROPERTIES
            )
            consumed = packetIdNumberOfBytesConsumed + 1
        else:
            mqttPubAckVariableHeader = MqttPubReplyMessageVariableHeader(
                packetId, 0, MqttProperties.NO_PROPERTIES
            )
            consumed = packetIdNumberOfBytesConsumed

        return Result(mqttPubAckVariableHeader, consumed)

    def _decode_reason_code_and_properties_variable_header(self, cursor: "_Cursor") -> Result:
        if self.bytesRemainingInVariablePart > 1:
            reasonCode = cursor.read_byte()
            propertiesResult = _decode_properties(cursor)
            properties = propertiesResult.value
            consumed = 1 + propertiesResult.numberOfBytesConsumed
        elif self.bytesRemainingInVariablePart > 0:
            reasonCode = cursor.read_byte()
            properties = MqttProperties.NO_PROPERTIES
            consumed = 1
        else:
            reasonCode = 0
            properties = MqttProperties.NO_PROPERTIES
            consumed = 0
        mqttReasonAndPropsVariableHeader = MqttReasonCodeAndPropertiesVariableHeader(reasonCode, properties)

        return Result(mqttReasonAndPropsVariableHeader, consumed)

    def _decode_publish_variable_header(self, channel: Any, cursor: "_Cursor", mqttFixedHeader: MqttFixedHeader) -> Result:
        mqttVersion = getMqttVersion(channel)
        decodedTopic = _decode_string(cursor)
        if not isValidPublishTopicName(decodedTopic.value):
            raise DecoderException(f"invalid publish topic name: {decodedTopic.value} (contains wildcards)")
        numberOfBytesConsumed = decodedTopic.numberOfBytesConsumed

        messageId = -1
        if mqttFixedHeader.qosLevel.value > 0:
            messageId = _decode_message_id(cursor)
            numberOfBytesConsumed += 2

        properties = None
        if mqttVersion == MqttVersion.MQTT_5:
            propertiesResult = _decode_properties(cursor)
            properties = propertiesResult.value
            numberOfBytesConsumed += propertiesResult.numberOfBytesConsumed
        else:
            properties = MqttProperties.NO_PROPERTIES

        mqttPublishVariableHeader = MqttPublishVariableHeader(decodedTopic.value, messageId, properties)
        return Result(mqttPublishVariableHeader, numberOfBytesConsumed)

    # ---------------------------------------------------------------- payload

    def _decode_payload(
        self,
        channel: Any,
        cursor: "_Cursor",
        messageType: MqttMessageType,
        bytesRemainingInVariablePart: int,  # noqa: N803
        variableHeader: Any,
    ) -> Result:
        if messageType == MqttMessageType.CONNECT:
            return self._decode_connection_payload(cursor, self.maxClientIdLength, variableHeader)
        if messageType == MqttMessageType.SUBSCRIBE:
            return self._decode_subscribe_payload(cursor, bytesRemainingInVariablePart)
        if messageType == MqttMessageType.SUBACK:
            return self._decode_suback_payload(cursor, bytesRemainingInVariablePart)
        if messageType == MqttMessageType.UNSUBSCRIBE:
            return self._decode_unsubscribe_payload(cursor, bytesRemainingInVariablePart)
        if messageType == MqttMessageType.UNSUBACK:
            return self._decode_unsuback_payload(cursor, bytesRemainingInVariablePart)
        if messageType == MqttMessageType.PUBLISH:
            return self._decode_publish_payload(cursor, bytesRemainingInVariablePart)
        # unknown payload , no byte consumed
        return Result(None, 0)

    def _decode_connection_payload(self, cursor: "_Cursor", maxClientIdLength: int, mqttConnectVariableHeader: MqttConnectVariableHeader) -> Result:
        decodedClientId = _decode_string(cursor)
        decodedClientIdValue = decodedClientId.value
        mqttVersion = fromProtocolNameAndLevel(
            mqttConnectVariableHeader.name, mqttConnectVariableHeader.version
        )
        if not isValidClientId(mqttVersion, maxClientIdLength, decodedClientIdValue):
            raise MqttIdentifierRejectedException(f"invalid clientIdentifier: {decodedClientIdValue}")
        numberOfBytesConsumed = decodedClientId.numberOfBytesConsumed

        decodedWillTopic: Result | None = None
        decodedWillMessage: bytes | None = None

        willProperties = None
        if mqttConnectVariableHeader.willFlag:  # noqa: N806
            if mqttVersion == MqttVersion.MQTT_5:
                propertiesResult = _decode_properties(cursor)
                willProperties = propertiesResult.value
                numberOfBytesConsumed += propertiesResult.numberOfBytesConsumed
            else:
                willProperties = MqttProperties.NO_PROPERTIES
            decodedWillTopic = _decode_string(cursor, 0, 32767)
            numberOfBytesConsumed += decodedWillTopic.numberOfBytesConsumed
            decodedWillMessage = _decode_byte_array(cursor)
            numberOfBytesConsumed += len(decodedWillMessage) + 2
        decodedUserName: Result | None = None  # noqa: N806
        decodedPassword: bytes | None = None  # noqa: N806
        if mqttConnectVariableHeader.hasUserName:
            decodedUserName = _decode_string(cursor)
            numberOfBytesConsumed += decodedUserName.numberOfBytesConsumed
        if mqttConnectVariableHeader.hasPassword:
            decodedPassword = _decode_byte_array(cursor)
            numberOfBytesConsumed += len(decodedPassword) + 2

        mqttConnectPayload = MqttConnectPayload(
            decodedClientId.value,
            willProperties,
            decodedWillTopic.value if decodedWillTopic is not None else None,
            decodedWillMessage,
            decodedUserName.value if decodedUserName is not None else None,
            decodedPassword,
        )
        return Result(mqttConnectPayload, numberOfBytesConsumed)

    def _decode_subscribe_payload(self, cursor: "_Cursor", bytesRemainingInVariablePart: int) -> Result:
        subscribeTopics: list[MqttTopicSubscription] = []
        numberOfBytesConsumed = 0
        while numberOfBytesConsumed < bytesRemainingInVariablePart:
            decodedTopicName = _decode_string(cursor)
            numberOfBytesConsumed += decodedTopicName.numberOfBytesConsumed
            # See 3.8.3.1 Subscription Options of MQTT 5.0 specification for optionByte details
            optionByte = cursor.read_unsigned_byte()

            qos = qos_of(optionByte & 0x03)
            noLocal = ((optionByte & 0x04) >> 2) == 1
            retainAsPublished = ((optionByte & 0x08) >> 3) == 1
            retainHandling = MqttSubscriptionOption.RetainedHandlingPolicy((optionByte & 0x30) >> 4)

            subscriptionOption = MqttSubscriptionOption(qos, noLocal, retainAsPublished, retainHandling)

            numberOfBytesConsumed += 1
            subscribeTopics.append(MqttTopicSubscription(decodedTopicName.value, option=subscriptionOption))
        return Result(MqttSubscribePayload(subscribeTopics), numberOfBytesConsumed)

    def _decode_suback_payload(self, cursor: "_Cursor", bytesRemainingInVariablePart: int) -> Result:
        grantedQos: list[int] = []  # noqa: N806
        numberOfBytesConsumed = 0
        while numberOfBytesConsumed < bytesRemainingInVariablePart:
            reasonCode = cursor.read_unsigned_byte()
            numberOfBytesConsumed += 1
            grantedQos.append(reasonCode)
        return Result(MqttSubAckPayload(grantedQos), numberOfBytesConsumed)

    def _decode_unsuback_payload(self, cursor: "_Cursor", bytesRemainingInVariablePart: int) -> Result:
        reasonCodes: list[int] = []
        numberOfBytesConsumed = 0
        while numberOfBytesConsumed < bytesRemainingInVariablePart:
            reasonCode = cursor.read_unsigned_byte()
            numberOfBytesConsumed += 1
            reasonCodes.append(reasonCode)
        return Result(MqttUnsubAckPayload(reasonCodes), numberOfBytesConsumed)

    def _decode_unsubscribe_payload(self, cursor: "_Cursor", bytesRemainingInVariablePart: int) -> Result:
        unsubscribeTopics: list[str] = []
        numberOfBytesConsumed = 0
        while numberOfBytesConsumed < bytesRemainingInVariablePart:
            decodedTopicName = _decode_string(cursor)
            numberOfBytesConsumed += decodedTopicName.numberOfBytesConsumed
            unsubscribeTopics.append(decodedTopicName.value)
        return Result(MqttUnsubscribePayload(unsubscribeTopics), numberOfBytesConsumed)

    def _decode_publish_payload(self, cursor: "_Cursor", bytesRemainingInVariablePart: int) -> Result:
        b = ByteBuf(cursor.read_bytes(bytesRemainingInVariablePart))
        return Result(b, bytesRemainingInVariablePart)


class _Replay(Exception):
    """netty's Signal.REPLAY: the buffer holds fewer bytes than the step reads."""


class _Cursor:
    """The cumulation buffer's reader cursor; every read past the end asks for more input."""

    def __init__(self, buffer: bytearray) -> None:
        self._buffer = buffer
        self.position = 0

    def discard_rest(self) -> None:
        self.position = len(self._buffer)

    def read_unsigned_byte(self) -> int:
        if self.position >= len(self._buffer):
            raise _Replay()
        value = self._buffer[self.position]
        self.position += 1
        return value

    def read_byte(self) -> int:
        return _signed8(self.read_unsigned_byte())

    def read_bytes(self, size: int) -> bytes:
        if size < 0 or self.position + size > len(self._buffer):
            raise _Replay()
        data = bytes(self._buffer[self.position : self.position + size])
        self.position += size
        return data

    def skip_bytes(self, size: int) -> None:
        if size < 0 or self.position + size > len(self._buffer):
            raise _Replay()
        self.position += size

    def peek_string(self, size: int) -> str:
        if size < 0 or self.position + size > len(self._buffer):
            raise _Replay()
        return bytes(self._buffer[self.position : self.position + size]).decode("utf-8", "replace")


def _signed8(value: int) -> int:
    return value - 256 if value >= 128 else value


def _decode_string(cursor: "_Cursor", minBytes: int = 0, maxBytes: int = 0x7FFFFFFF) -> Result:  # noqa: N803
    size = _decode_msb_lsb(cursor)
    numberOfBytesConsumed = 2
    if size < minBytes or size > maxBytes:
        cursor.skip_bytes(size)
        numberOfBytesConsumed += size
        return Result(None, numberOfBytesConsumed)
    s = cursor.peek_string(size)
    cursor.skip_bytes(size)
    numberOfBytesConsumed += size
    return Result(s, numberOfBytesConsumed)


def _decode_byte_array(cursor: "_Cursor") -> bytes:
    """@return the decoded byte[], numberOfBytesConsumed = byte[].length + 2 (the caller adds
    the length itself, as netty's does)."""
    size = _decode_msb_lsb(cursor)
    return cursor.read_bytes(size)


def _decode_message_id(cursor: "_Cursor") -> int:
    """@return messageId with numberOfBytesConsumed is 2"""
    messageId = _decode_msb_lsb(cursor)
    if not isValidMessageId(messageId):
        raise DecoderException(f"invalid messageId: {messageId}")
    return messageId


def _decode_msb_lsb(cursor: "_Cursor") -> int:
    """numberOfBytesConsumed = 2. return decoded result."""
    msbSize = cursor.read_unsigned_byte()  # noqa: N806
    lsbSize = cursor.read_unsigned_byte()  # noqa: N806
    result = msbSize << 8 | lsbSize
    if result < 0 or result > 65535:
        result = -1
    return result


def _decode_properties(cursor: "_Cursor") -> Result:
    """decodeVariableByteInteger and the property switch of netty's decodeProperties."""
    propertiesLength = _decode_variable_byte_integer(cursor)  # noqa: N806
    totalPropertiesLength, numberOfBytesConsumed = propertiesLength  # noqa: N806

    decodedProperties = MqttProperties()
    while numberOfBytesConsumed < totalPropertiesLength:
        propertyId, consumed = _decode_variable_byte_integer(cursor)
        propertyIdValue = propertyId
        numberOfBytesConsumed += consumed
        propertyType = propertyTypeOf(propertyIdValue)
        if propertyType is None:
            # shouldn't reach here
            raise DecoderException(f"Unknown property type: {propertyType}")
        if propertyType in (
            "PAYLOAD_FORMAT_INDICATOR",
            "REQUEST_PROBLEM_INFORMATION",
            "REQUEST_RESPONSE_INFORMATION",
            "MAXIMUM_QOS",
            "RETAIN_AVAILABLE",
            "WILDCARD_SUBSCRIPTION_AVAILABLE",
            "SUBSCRIPTION_IDENTIFIER_AVAILABLE",
            "SHARED_SUBSCRIPTION_AVAILABLE",
        ):
            b1 = cursor.read_unsigned_byte()
            numberOfBytesConsumed += 1
            decodedProperties.add(IntegerProperty(propertyIdValue, b1))
        elif propertyType in ("SERVER_KEEP_ALIVE", "RECEIVE_MAXIMUM", "TOPIC_ALIAS_MAXIMUM", "TOPIC_ALIAS"):
            int2BytesResult = _decode_msb_lsb(cursor)
            numberOfBytesConsumed += 2
            decodedProperties.add(IntegerProperty(propertyIdValue, int2BytesResult))
        elif propertyType in (
            "PUBLICATION_EXPIRY_INTERVAL",
            "SESSION_EXPIRY_INTERVAL",
            "WILL_DELAY_INTERVAL",
            "MAXIMUM_PACKET_SIZE",
        ):
            maxPacketSize = int.from_bytes(cursor.read_bytes(4), "big", signed=True)
            numberOfBytesConsumed += 4
            decodedProperties.add(IntegerProperty(propertyIdValue, maxPacketSize))
        elif propertyType == "SUBSCRIPTION_IDENTIFIER":
            vbIntegerResult = _decode_variable_byte_integer(cursor)
            numberOfBytesConsumed += vbIntegerResult[1]
            decodedProperties.add(IntegerProperty(propertyIdValue, vbIntegerResult[0]))
        elif propertyType in (
            "CONTENT_TYPE",
            "RESPONSE_TOPIC",
            "ASSIGNED_CLIENT_IDENTIFIER",
            "AUTHENTICATION_METHOD",
            "RESPONSE_INFORMATION",
            "SERVER_REFERENCE",
            "REASON_STRING",
        ):
            stringResult = _decode_string(cursor)
            numberOfBytesConsumed += stringResult.numberOfBytesConsumed
            decodedProperties.add(StringProperty(propertyIdValue, stringResult.value))
        elif propertyType == "USER_PROPERTY":
            keyResult = _decode_string(cursor)
            valueResult = _decode_string(cursor)
            numberOfBytesConsumed += keyResult.numberOfBytesConsumed
            numberOfBytesConsumed += valueResult.numberOfBytesConsumed
            decodedProperties.add(UserProperties([StringPair(keyResult.value, valueResult.value)]))
        elif propertyType in ("CORRELATION_DATA", "AUTHENTICATION_DATA"):
            binaryDataResult = _decode_byte_array(cursor)
            numberOfBytesConsumed += len(binaryDataResult) + 2
            decodedProperties.add(BinaryProperty(propertyIdValue, binaryDataResult))

    return Result(decodedProperties, numberOfBytesConsumed)


def _decode_variable_byte_integer(cursor: "_Cursor") -> tuple[int, int]:
    """See 1.5.5 Variable Byte Integer section of MQTT 5.0 specification for encoding/decoding
    rules.  Returns (decoded integer, numberOfBytesConsumed); raises DecoderException where
    bad MQTT protocol limits Remaining Length."""
    remainingLength = 0
    multiplier = 1
    digit = 0
    loops = 0
    while True:
        digit = cursor.read_unsigned_byte()
        remainingLength += (digit & 127) * multiplier
        multiplier *= 128
        loops += 1
        if not ((digit & 128) != 0 and loops < 4):
            break

    if loops == 4 and (digit & 128) != 0:
        raise DecoderException("MQTT protocol limits Remaining Length to 4 bytes")
    return remainingLength, loops

