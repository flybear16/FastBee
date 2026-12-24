"""io.netty.handler.codec.mqtt.MqttEncoder, ported from netty 4.1.92: a MqttMessage out, the
wire bytes back.  The fixed header's qosLevel is written into the first byte even for the ack
packets, so a PUBACK built from a QoS 1 PUBLISH goes on the wire with byte1 0x42 — the Java
broker does the same."""

from __future__ import annotations

from typing import Any

from fastbee.app.mqtt.codec.mqtt_codec_util import getMqttVersion, isValidClientId, setMqttVersion
from fastbee.app.mqtt.codec.mqtt_constant import DEFAULT_MAX_CLIENT_ID_LENGTH
from fastbee.app.mqtt.codec.mqtt_errors import (
    EncoderException,
    MqttIdentifierRejectedException,
)
from fastbee.app.mqtt.codec.mqtt_message import MqttMessage, MqttPublishMessage, MqttUnsubAckMessage
from fastbee.app.mqtt.codec.mqtt_properties import (
    MqttProperties,
    propertyTypeOf,
)
from fastbee.app.mqtt.codec.mqtt_version import MqttVersion, fromProtocolNameAndLevel

_EMPTY = b""


def doEncode(channel: Any, message: Any) -> bytes:
    """This is the main encoding method.  It's only visible for testing."""
    messageType = str(message.fixedHeader().messageType)
    if messageType == "CONNECT":
        return _encode_connect_message(channel, message)
    if messageType == "CONNACK":
        return _encode_conn_ack_message(channel, message)
    if messageType == "PUBLISH":
        return _encode_publish_message(channel, message)
    if messageType == "SUBSCRIBE":
        return _encode_subscribe_message(channel, message)
    if messageType == "UNSUBSCRIBE":
        return _encode_unsubscribe_message(channel, message)
    if messageType == "SUBACK":
        return _encode_sub_ack_message(channel, message)
    if messageType == "UNSUBACK":
        if isinstance(message, MqttUnsubAckMessage):
            return _encode_unsub_ack_message(channel, message)
        return _encode_message_with_only_single_byte_fixed_header_and_message_id(message)
    if messageType in ("PUBACK", "PUBREC", "PUBREL", "PUBCOMP"):
        return _encode_pub_reply_message(channel, message)
    if messageType in ("DISCONNECT", "AUTH"):
        return _encode_reason_code_plus_properties_message(channel, message)
    if messageType in ("PINGREQ", "PINGRESP"):
        return _encode_message_with_only_single_byte_fixed_header(message)
    raise ValueError(f"Unknown message type: {message.fixedHeader().messageType.value}")


def _encode_connect_message(channel: Any, message: Any) -> bytes:
    payloadBufferSize = 0

    mqttFixedHeader = message.fixedHeader()
    variableHeader = message.variableHeader()
    payload = message.payload()
    mqttVersion = fromProtocolNameAndLevel(variableHeader.name, variableHeader.version)
    setMqttVersion(channel, mqttVersion)

    # as MQTT 3.1 & 3.1.1 spec, If the User Name Flag is set to 0, the Password Flag MUST be set to 0
    if not variableHeader.hasUserName and variableHeader.hasPassword:
        raise EncoderException("Without a username, the password MUST be not set")

    # Client id
    clientIdentifier = payload.clientIdentifier
    if not isValidClientId(mqttVersion, DEFAULT_MAX_CLIENT_ID_LENGTH, clientIdentifier):
        raise MqttIdentifierRejectedException(f"invalid clientIdentifier: {clientIdentifier}")
    clientIdentifierBytes = _utf8_bytes(clientIdentifier)
    payloadBufferSize += 2 + clientIdentifierBytes

    # Will topic and message
    willTopic = payload.willTopic
    willTopicBytes = _nullable_utf8_bytes(willTopic)
    willMessage = payload.willMessageInBytes
    willMessageBytes = willMessage if willMessage is not None else b""
    if variableHeader.willFlag:
        payloadBufferSize += 2 + willTopicBytes
        payloadBufferSize += 2 + len(willMessageBytes)

    userName = payload.userName
    userNameBytes = _nullable_utf8_bytes(userName)
    if variableHeader.hasUserName:
        payloadBufferSize += 2 + userNameBytes

    password = payload.passwordInBytes
    passwordBytes = password if password is not None else b""
    if variableHeader.hasPassword:
        payloadBufferSize += 2 + len(passwordBytes)

    # Fixed and variable header
    protocolNameBytes = mqttVersion.protocolNameBytes()
    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)

    willPropertiesBuf = _EMPTY
    if variableHeader.willFlag:
        willPropertiesBuf = _encode_propertiesIfNeeded(mqttVersion, payload.willProperties)
        payloadBufferSize += len(willPropertiesBuf)

    variableHeaderBufferSize = 2 + len(protocolNameBytes) + 4 + len(propertiesBuf)

    variablePartSize = variableHeaderBufferSize + payloadBufferSize
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(mqttFixedHeader))
    _write_variable_length_int(buf, variablePartSize)

    buf += len(protocolNameBytes).to_bytes(2, "big")
    buf += protocolNameBytes

    buf.append(variableHeader.version)
    buf.append(_get_conn_variable_header_flag(variableHeader))
    buf += variableHeader.keepAliveTimeSeconds.to_bytes(2, "big")
    buf += propertiesBuf

    # Payload
    _write_exact_utf8_string(buf, clientIdentifier, clientIdentifierBytes)
    if variableHeader.willFlag:
        buf += willPropertiesBuf
        _write_exact_utf8_string(buf, willTopic, willTopicBytes)
        buf += len(willMessageBytes).to_bytes(2, "big")
        buf += willMessageBytes
    if variableHeader.hasUserName:
        _write_exact_utf8_string(buf, userName, userNameBytes)
    if variableHeader.hasPassword:
        buf += len(passwordBytes).to_bytes(2, "big")
        buf += passwordBytes
    return bytes(buf)


def _get_conn_variable_header_flag(variableHeader: Any) -> int:
    flagByte = 0
    if variableHeader.hasUserName:
        flagByte |= 0x80
    if variableHeader.hasPassword:
        flagByte |= 0x40
    if variableHeader.willRetain:
        flagByte |= 0x20
    flagByte |= (variableHeader.willQos & 0x03) << 3
    if variableHeader.willFlag:
        flagByte |= 0x04
    if variableHeader.cleanSession:
        flagByte |= 0x02
    return flagByte


def _encode_conn_ack_message(channel: Any, message: Any) -> bytes:
    mqttVersion = getMqttVersion(channel)
    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)

    buf = bytearray()
    buf.append(_get_fixed_header_byte1(message.fixedHeader()))
    _write_variable_length_int(buf, 2 + len(propertiesBuf))
    buf.append(0x01 if message.variableHeader().sessionPresent else 0x00)
    buf.append(message.variableHeader().connectReturnCode.byteValue & 0xFF)
    buf += propertiesBuf
    return bytes(buf)


def _encode_subscribe_message(channel: Any, message: Any) -> bytes:
    mqttVersion = getMqttVersion(channel)
    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)

    variableHeaderBufferSize = 2 + len(propertiesBuf)
    payloadBufferSize = 0

    mqttFixedHeader = message.fixedHeader()
    variableHeader = message.variableHeader()
    payload = message.payload()

    for topic in payload.topicSubscriptions:
        topicName = topic.topicName()
        topicNameBytes = _utf8_bytes(topicName)
        payloadBufferSize += 2 + topicNameBytes
        payloadBufferSize += 1

    variablePartSize = variableHeaderBufferSize + payloadBufferSize
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(mqttFixedHeader))
    _write_variable_length_int(buf, variablePartSize)

    # Variable Header
    messageId = variableHeader.messageId
    buf += messageId.to_bytes(2, "big")
    buf += propertiesBuf

    # Payload
    for topic in payload.topicSubscriptions:
        _write_unsafe_utf8_string(buf, topic.topicName())
        if mqttVersion in (MqttVersion.MQTT_3_1_1, MqttVersion.MQTT_3_1):
            buf.append(topic.qualityOfService().value)
        else:
            option = topic.option

            optionEncoded = option.retainedHandling.value << 4
            if option.retainAsPublished:
                optionEncoded |= 0x08
            if option.noLocal:
                optionEncoded |= 0x04
            optionEncoded |= option.qos.value

            buf.append(optionEncoded)

    return bytes(buf)


def _encode_unsubscribe_message(channel: Any, message: Any) -> bytes:
    mqttVersion = getMqttVersion(channel)
    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)

    variableHeaderBufferSize = 2 + len(propertiesBuf)
    payloadBufferSize = 0

    mqttFixedHeader = message.fixedHeader()
    variableHeader = message.variableHeader()
    payload = message.payload()

    for topicName in payload.topics:
        topicNameBytes = _utf8_bytes(topicName)
        payloadBufferSize += 2 + topicNameBytes

    variablePartSize = variableHeaderBufferSize + payloadBufferSize
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(mqttFixedHeader))
    _write_variable_length_int(buf, variablePartSize)

    # Variable Header
    messageId = variableHeader.messageId
    buf += messageId.to_bytes(2, "big")
    buf += propertiesBuf

    # Payload
    for topicName in payload.topics:
        _write_unsafe_utf8_string(buf, topicName)

    return bytes(buf)


def _encode_sub_ack_message(channel: Any, message: Any) -> bytes:
    mqttVersion = getMqttVersion(channel)
    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)
    variableHeaderBufferSize = 2 + len(propertiesBuf)
    payloadBufferSize = len(message.payload().grantedQoSLevels())
    variablePartSize = variableHeaderBufferSize + payloadBufferSize
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(message.fixedHeader()))
    _write_variable_length_int(buf, variablePartSize)
    buf += message.variableHeader().messageId.to_bytes(2, "big")
    buf += propertiesBuf
    for code in message.payload().reasonCodes:
        buf.append(code)

    return bytes(buf)


def _encode_unsub_ack_message(channel: Any, message: Any) -> bytes:
    mqttVersion = getMqttVersion(channel)
    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)
    variableHeaderBufferSize = 2 + len(propertiesBuf)
    payload = message.payload()
    payloadBufferSize = 0 if payload is None else len(payload.unsubscribeReasonCodes)
    variablePartSize = variableHeaderBufferSize + payloadBufferSize
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(message.fixedHeader()))
    _write_variable_length_int(buf, variablePartSize)
    buf += message.variableHeader().messageId.to_bytes(2, "big")
    buf += propertiesBuf

    if payload is not None:
        for reasonCode in payload.unsubscribeReasonCodes:
            buf.append(reasonCode)

    return bytes(buf)


def _encode_publish_message(channel: Any, message: MqttPublishMessage) -> bytes:
    mqttVersion = getMqttVersion(channel)
    mqttFixedHeader = message.fixedHeader()
    variableHeader = message.variableHeader()
    payload = message.payload()

    topicName = variableHeader.topicName
    topicNameBytes = _utf8_bytes(topicName)

    propertiesBuf = _encode_propertiesIfNeeded(mqttVersion, message.variableHeader().properties)

    variableHeaderBufferSize = (
        2 + topicNameBytes + (2 if mqttFixedHeader.qosLevel.value > 0 else 0) + len(propertiesBuf)
    )
    payloadBufferSize = payload.readableBytes()
    variablePartSize = variableHeaderBufferSize + payloadBufferSize

    buf = bytearray()
    buf.append(_get_fixed_header_byte1(mqttFixedHeader))
    _write_variable_length_int(buf, variablePartSize)
    _write_exact_utf8_string(buf, topicName, topicNameBytes)
    if mqttFixedHeader.qosLevel.value > 0:
        buf += variableHeader.packetId.to_bytes(2, "big")
    buf += propertiesBuf
    buf += payload.getBytes()

    return bytes(buf)


def _encode_pub_reply_message(channel: Any, message: MqttMessage) -> bytes:
    from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttPubReplyMessageVariableHeader

    if isinstance(message.variableHeader(), MqttPubReplyMessageVariableHeader):
        mqttFixedHeader = message.fixedHeader()
        variableHeader = message.variableHeader()
        msgId = variableHeader.messageId

        mqttVersion = getMqttVersion(channel)
        if mqttVersion == MqttVersion.MQTT_5 and (
            variableHeader.reasonCode != MqttPubReplyMessageVariableHeader.REASON_CODE_OK
            or not variableHeader.properties.isEmpty()
        ):
            propertiesBuf = _encode_properties(variableHeader.properties)
            includeReasonCode = True
            variableHeaderBufferSize = 3 + len(propertiesBuf)
        else:
            propertiesBuf = _EMPTY
            includeReasonCode = False
            variableHeaderBufferSize = 2

        buf = bytearray()
        buf.append(_get_fixed_header_byte1(mqttFixedHeader))
        _write_variable_length_int(buf, variableHeaderBufferSize)
        buf += msgId.to_bytes(2, "big")
        if includeReasonCode:
            buf.append(variableHeader.reasonCode)
        buf += propertiesBuf

        return bytes(buf)
    return _encode_message_with_only_single_byte_fixed_header_and_message_id(message)


def _encode_message_with_only_single_byte_fixed_header_and_message_id(message: MqttMessage) -> bytes:
    mqttFixedHeader = message.fixedHeader()
    variableHeader = message.variableHeader()
    msgId = variableHeader.messageId

    variableHeaderBufferSize = 2  # variable part only has a message id
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(mqttFixedHeader))
    _write_variable_length_int(buf, variableHeaderBufferSize)
    buf += msgId.to_bytes(2, "big")

    return bytes(buf)


def _encode_reason_code_plus_properties_message(channel: Any, message: MqttMessage) -> bytes:
    from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttReasonCodeAndPropertiesVariableHeader

    if isinstance(message.variableHeader(), MqttReasonCodeAndPropertiesVariableHeader):
        mqttVersion = getMqttVersion(channel)
        mqttFixedHeader = message.fixedHeader()
        variableHeader = message.variableHeader()

        if mqttVersion == MqttVersion.MQTT_5 and (
            variableHeader.reasonCode != MqttReasonCodeAndPropertiesVariableHeader.REASON_CODE_OK
            or not variableHeader.properties.isEmpty()
        ):
            propertiesBuf = _encode_properties(variableHeader.properties)
            includeReasonCode = True
            variableHeaderBufferSize = 1 + len(propertiesBuf)
        else:
            propertiesBuf = _EMPTY
            includeReasonCode = False
            variableHeaderBufferSize = 0

        buf = bytearray()
        buf.append(_get_fixed_header_byte1(mqttFixedHeader))
        _write_variable_length_int(buf, variableHeaderBufferSize)
        if includeReasonCode:
            buf.append(variableHeader.reasonCode)
        buf += propertiesBuf

        return bytes(buf)
    return _encode_message_with_only_single_byte_fixed_header(message)


def _encode_message_with_only_single_byte_fixed_header(message: MqttMessage) -> bytes:
    mqttFixedHeader = message.fixedHeader()
    buf = bytearray()
    buf.append(_get_fixed_header_byte1(mqttFixedHeader))
    buf.append(0)

    return bytes(buf)


def _encode_propertiesIfNeeded(mqttVersion: MqttVersion, mqttProperties: MqttProperties | None) -> bytes:  # noqa: N802
    if mqttVersion == MqttVersion.MQTT_5:
        return _encode_properties(mqttProperties)
    return _EMPTY


def _encode_properties(mqttProperties: MqttProperties | None) -> bytes:
    # encode also the Properties part
    propertiesBuf = bytearray()
    if mqttProperties is not None:
        for property in mqttProperties.listAll():  # noqa: A002
            propertyType = propertyTypeOf(property.propertyId)
            if propertyType is None:
                # shouldn't reach here
                raise EncoderException(f"Unknown property type: {propertyType}")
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
                _write_variable_length_int(propertiesBuf, property.propertyId)
                propertiesBuf.append(property.value & 0xFF)
            elif propertyType in ("SERVER_KEEP_ALIVE", "RECEIVE_MAXIMUM", "TOPIC_ALIAS_MAXIMUM", "TOPIC_ALIAS"):
                _write_variable_length_int(propertiesBuf, property.propertyId)
                propertiesBuf += (property.value & 0xFFFF).to_bytes(2, "big")
            elif propertyType in (
                "PUBLICATION_EXPIRY_INTERVAL",
                "SESSION_EXPIRY_INTERVAL",
                "WILL_DELAY_INTERVAL",
                "MAXIMUM_PACKET_SIZE",
            ):
                _write_variable_length_int(propertiesBuf, property.propertyId)
                propertiesBuf += int(property.value).to_bytes(4, "big", signed=True)
            elif propertyType == "SUBSCRIPTION_IDENTIFIER":
                _write_variable_length_int(propertiesBuf, property.propertyId)
                _write_variable_length_int(propertiesBuf, property.value)
            elif propertyType in (
                "CONTENT_TYPE",
                "RESPONSE_TOPIC",
                "ASSIGNED_CLIENT_IDENTIFIER",
                "AUTHENTICATION_METHOD",
                "RESPONSE_INFORMATION",
                "SERVER_REFERENCE",
                "REASON_STRING",
            ):
                _write_variable_length_int(propertiesBuf, property.propertyId)
                _write_eager_utf8_string(propertiesBuf, property.value)
            elif propertyType == "USER_PROPERTY":
                pairs = property.value
                for pair in pairs:
                    _write_variable_length_int(propertiesBuf, property.propertyId)
                    _write_eager_utf8_string(propertiesBuf, pair.key)
                    _write_eager_utf8_string(propertiesBuf, pair.value)
            elif propertyType in ("CORRELATION_DATA", "AUTHENTICATION_DATA"):
                _write_variable_length_int(propertiesBuf, property.propertyId)
                propertiesBuf += len(property.value).to_bytes(2, "big")
                propertiesBuf += property.value
    propertiesHeaderBuf = bytearray()
    _write_variable_length_int(propertiesHeaderBuf, len(propertiesBuf))
    propertiesHeaderBuf += propertiesBuf

    return bytes(propertiesHeaderBuf)


def _get_fixed_header_byte1(header: Any) -> int:
    ret = 0
    ret |= header.messageType.value << 4
    if header.isDup:
        ret |= 0x08
    ret |= header.qosLevel.value << 1
    if header.isRetain:
        ret |= 0x01
    return ret


def _write_variable_length_int(buf: bytearray, num: int) -> None:
    while True:
        digit = num % 128
        num //= 128
        if num > 0:
            digit |= 0x80
        buf.append(digit)
        if not num > 0:
            break


def _utf8_bytes(s: str) -> int:
    return len(s.encode("utf-8"))


def _nullable_utf8_bytes(s: str | None) -> int:
    return 0 if s is None else _utf8_bytes(s)


def _write_exact_utf8_string(buf: bytearray, s: str, utf8Length: int) -> None:  # noqa: N803
    buf += utf8Length.to_bytes(2, "big")
    if utf8Length > 0:
        buf += s.encode("utf-8")


def _write_eager_utf8_string(buf: bytearray, s: str | None) -> None:
    data = b"" if s is None else s.encode("utf-8")
    buf += len(data).to_bytes(2, "big")
    buf += data


def _write_unsafe_utf8_string(buf: bytearray, s: str | None) -> None:
    data = b"" if s is None else s.encode("utf-8")
    buf += len(data).to_bytes(2, "big")
    buf += data


def _get_variable_length_int(num: int) -> int:
    count = 0
    while True:
        num //= 128
        count += 1
        if not num > 0:
            break
    return count
