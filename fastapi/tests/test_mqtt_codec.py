"""The MQTT 3.1.1 codec of fastbee/app/mqtt/codec: bytes in, packets out, and back; netty's
limits and exception texts; TopicsUtils.matchTopic and validTopicFilter."""

from __future__ import annotations

import struct

import pytest

from fastbee.app.common.utils.gateway.mq.topics_utils import TopicsUtils
from fastbee.app.mqtt.codec.mqtt_codec_util import isValidClientId, isValidPublishTopicName
from fastbee.app.mqtt.codec.mqtt_connect_return_code import MqttConnectReturnCode
from fastbee.app.mqtt.codec.mqtt_constant import DEFAULT_MAX_BYTES_IN_MESSAGE, DEFAULT_MAX_CLIENT_ID_LENGTH
from fastbee.app.mqtt.codec.mqtt_decoder import MqttDecoder
from fastbee.app.mqtt.codec.mqtt_encoder import doEncode
from fastbee.app.mqtt.codec.mqtt_errors import (
    DecoderException,
    MqttIdentifierRejectedException,
    MqttUnacceptableProtocolVersionException,
)
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message import MqttSubAckMessage
from fastbee.app.mqtt.codec.mqtt_message_factory import newMessage
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_payloads import MqttSubAckPayload
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.codec.mqtt_variable_headers import (
    MqttConnAckVariableHeader,
    MqttMessageIdVariableHeader,
)
from fastbee.app.mqtt.codec.mqtt_version import fromProtocolNameAndLevel


class Channel:
    """The channel attribute stand-in the codec's version key lives on."""

    def __init__(self) -> None:
        self.attrs: dict = {}


def connect_packet(client_id: bytes = b"S&dev1&1&1", user: bytes = b"u", password: bytes = b"p") -> bytes:
    variable = b"\x00\x04MQTT\x04\xc2\x00\x3c"  # MQTT/4, user+password, clean, 60 s
    payload = (
        struct.pack(">H", len(client_id)) + client_id
        + struct.pack(">H", len(user)) + user
        + struct.pack(">H", len(password)) + password
    )
    body = variable + payload
    return bytes([0x10, len(body)]) + body


def publish_packet(topic: bytes, payload: bytes, qos: int = 0, packet_id: int | None = None) -> bytes:
    body = struct.pack(">H", len(topic)) + topic
    if qos > 0:
        body += struct.pack(">H", packet_id)
    body += payload
    byte1 = 0x30 | (qos << 1)
    return bytes([byte1, len(body)]) + body


def subscribe_packet(message_id: int, topic: bytes, qos: int = 1) -> bytes:
    body = struct.pack(">H", message_id) + struct.pack(">H", len(topic)) + topic + bytes([qos])
    return bytes([0x82, len(body)]) + body


# ---------------------------------------------------------------- decode


def test_decodes_connect() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, connect_packet())
    assert len(messages) == 1
    message = messages[0]
    assert message.fixedHeader().messageType == MqttMessageType.CONNECT
    assert message.payload().clientIdentifier == "S&dev1&1&1"
    assert message.payload().userName == "u"
    assert message.payload().passwordInBytes == b"p"
    header = message.variableHeader()
    assert header.name == "MQTT" and header.version == 4
    assert header.cleanSession is True
    assert header.keepAliveTimeSeconds == 60
    assert channel.attrs["NETTY_CODEC_MQTT_VERSION"] == fromProtocolNameAndLevel("MQTT", 4)


def test_decodes_connect_split_over_reads() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    packet = connect_packet()
    assert decoder.feed(channel, packet[:5]) == []
    messages = decoder.feed(channel, packet[5:])
    assert messages[0].payload().clientIdentifier == "S&dev1&1&1"


def test_decodes_two_packets_in_one_read() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, connect_packet() + b"\xc0\x00")  # CONNECT + PINGREQ
    assert [m.fixedHeader().messageType for m in messages] == [MqttMessageType.CONNECT, MqttMessageType.PINGREQ]


def test_decodes_publish_with_qos() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    message = decoder.feed(channel, publish_packet(b"a/b", b"hello", qos=1, packet_id=18))[0]
    assert message.variableHeader().topicName == "a/b"
    assert message.variableHeader().packetId == 18
    assert message.payload().getBytes() == b"hello"
    assert message.fixedHeader().qosLevel == MqttQoS.AT_LEAST_ONCE


def test_publish_payload_takes_the_whole_remainder() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    message = decoder.feed(channel, publish_packet(b"t", b"\x00\x12\x34\x56", qos=0))[0]
    assert message.payload().getBytes() == b"\x00\x12\x34\x56"


def test_qos_three_publish_is_a_decoder_failure_with_netty_text() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, bytes([0x36, 0x04, 0x00, 0x04]))
    assert len(messages) == 1
    result = messages[0].decoderResult()
    assert result.isFailure()
    assert isinstance(result.cause, DecoderException)
    assert str(result.cause) == "Illegal QOS Level in fixed header of PUBLISH message (3)"


def test_bad_fixed_header_flags_fail_with_netty_text() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    # PINGREQ with the dup bit set
    messages = decoder.feed(channel, bytes([0xC8, 0x00]))
    assert messages[0].decoderResult().cause is not None
    assert "Illegal BIT 3 in fixed header of PINGREQ message, must be 0, found 1" == str(
        messages[0].decoderResult().cause
    )


def test_after_a_failure_everything_is_discarded() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, bytes([0x36, 0x04]))  # qos 3
    assert messages[0].decoderResult().isFailure()
    assert decoder.feed(channel, connect_packet()) == []


def test_unknown_message_type_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, bytes([0x00, 0x00]))  # type 0
    assert messages[0].decoderResult().isFailure()


def test_remaining_length_over_four_digits_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, bytes([0xC0, 0xFF, 0xFF, 0xFF, 0xFF, 0x7F]))
    assert "remaining length exceeds 4 digits (PINGREQ)" == str(messages[0].decoderResult().cause)


def test_invalid_message_id_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    packet = publish_packet(b"a/b", b"x", qos=1, packet_id=0)
    messages = decoder.feed(channel, packet)
    assert "invalid messageId: 0" == str(messages[0].decoderResult().cause)


def test_wildcard_publish_topic_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    packet = publish_packet(b"a/#", b"x")
    messages = decoder.feed(channel, packet)
    assert "invalid publish topic name: a/# (contains wildcards)" == str(messages[0].decoderResult().cause)


def test_connect_with_bad_protocol_level_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    body = b"\x00\x04MQTT\x09\x00\x3c\x00\x00" + b"\x00\x01x"
    messages = decoder.feed(channel, bytes([0x10, len(body)]) + body)
    cause = messages[0].decoderResult().cause
    assert isinstance(cause, MqttUnacceptableProtocolVersionException)
    assert str(cause) == "MQTT is an unknown protocol name"


def test_connect_with_wrong_protocol_name_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    body = b"\x00\x06MQIsdp\x04\x00\x3c\x00\x00" + b"\x00\x01x"
    messages = decoder.feed(channel, bytes([0x10, len(body)]) + body)
    assert str(messages[0].decoderResult().cause) == "MQIsdp and 4 don't match"


def test_connect_non_zero_reserved_flag_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    body = b"\x00\x04MQTT\x04\xc3\x00\x3c\x00\x00" + b"\x00\x01x"  # 0xc3: reserved bit set
    messages = decoder.feed(channel, bytes([0x10, len(body)]) + body)
    assert "non-zero reserved flag" == str(messages[0].decoderResult().cause)


def test_connect_with_empty_client_id_is_valid_on_3_1_1() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    body = b"\x00\x04MQTT\x04\x02\x00\x3c" + b"\x00\x00"  # the empty client identifier
    messages = decoder.feed(channel, bytes([0x10, len(body)]) + body)
    assert messages[0].payload().clientIdentifier == ""


def test_connect_with_long_client_id_is_rejected_only_on_3_1() -> None:
    # MQTT 3.1.1 accepts any length; MQTT 3.1 (MQIsdp) accepts 1..23
    assert isValidClientId(fromProtocolNameAndLevel("MQTT", 4), 23, "x" * 300)
    assert not isValidClientId(fromProtocolNameAndLevel("MQIsdp", 3), 23, "x" * 24)
    assert isValidClientId(fromProtocolNameAndLevel("MQIsdp", 3), 23, "x" * 23)
    channel = Channel()
    decoder = MqttDecoder(maxBytesInMessage=DEFAULT_MAX_BYTES_IN_MESSAGE, maxClientIdLength=23)
    body = b"\x00\x06MQIsdp\x03\xc2\x00\x3c" + struct.pack(">H", 24) + b"x" * 24 + b"\x00\x00"
    messages = decoder.feed(channel, bytes([0x10, len(body)]) + body)
    cause = messages[0].decoderResult().cause
    assert isinstance(cause, MqttIdentifierRejectedException)
    assert str(cause) == f"invalid clientIdentifier: {'x' * 24}"


def test_subscribe_with_qos_two_fixed_header_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    messages = decoder.feed(channel, bytes([0x84, 0x02, 0x00, 0x01]))  # SUBSCRIBE must be qos 1
    assert "Illegal QOS Level in fixed header of SUBSCRIBE message, must be 1, found 2" == str(
        messages[0].decoderResult().cause
    )


def test_subscribe_decodes_topic_filters() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    decoder.feed(channel, connect_packet())  # the version attribute set
    message = decoder.feed(channel, subscribe_packet(10, b"/a/b", qos=1))[0]
    subscriptions = message.payload().topicSubscriptions
    assert [s.topicName() for s in subscriptions] == ["/a/b"]
    assert subscriptions[0].qualityOfService() == MqttQoS.AT_LEAST_ONCE


def test_too_large_message_fails_and_discards() -> None:
    channel = Channel()
    decoder = MqttDecoder(maxBytesInMessage=8)
    payload = b"x" * 20
    packet = publish_packet(b"t", payload)
    messages = decoder.feed(channel, packet)
    assert "too large message: " in str(messages[0].decoderResult().cause)
    assert decoder.feed(channel, b"\xc0\x00") == []


def test_non_zero_remaining_payload_fails() -> None:
    channel = Channel()
    decoder = MqttDecoder()
    # PINGREQ has no payload and no variable header: a remaining length of 1 never gets consumed
    messages = decoder.feed(channel, bytes([0xC0, 0x01, 0x00]))
    assert "non-zero remaining payload bytes: 1 (PINGREQ)" == str(messages[0].decoderResult().cause)


# ---------------------------------------------------------------- encode


def test_encodes_connack_accepted() -> None:
    channel = Channel()
    message = newMessage(
        MqttFixedHeader(MqttMessageType.CONNACK, False, MqttQoS.AT_MOST_ONCE, False, 0x02),
        MqttConnAckVariableHeader(MqttConnectReturnCode.CONNECTION_ACCEPTED, False),
        None,
    )
    assert doEncode(channel, message) == bytes([0x20, 0x02, 0x00, 0x00])


def test_encodes_connack_bad_credentials() -> None:
    channel = Channel()
    message = newMessage(
        MqttFixedHeader(MqttMessageType.CONNACK, False, MqttQoS.AT_MOST_ONCE, False, 0x02),
        MqttConnAckVariableHeader(MqttConnectReturnCode.CONNECTION_REFUSED_BAD_USER_NAME_OR_PASSWORD, False),
        None,
    )
    assert doEncode(channel, message) == bytes([0x20, 0x02, 0x00, 0x04])


def test_encodes_pingresp() -> None:
    channel = Channel()
    message = newMessage(MqttFixedHeader(MqttMessageType.PINGRESP, False, MqttQoS.AT_MOST_ONCE, False, 0), None, None)
    assert doEncode(channel, message) == bytes([0xD0, 0x00])


def test_encodes_puback_of_a_qos_message_with_its_qos_bits() -> None:
    """MqttPublish.callBack builds the PUBACK fixed header from the publish's qos level: the
    ack of a QoS 1 PUBLISH goes on the wire with byte1 0x42."""
    channel = Channel()
    message = MqttSubAckMessage(
        MqttFixedHeader(MqttMessageType.PUBACK, False, MqttQoS.AT_LEAST_ONCE, False, 0),
        getattr(MqttMessageIdVariableHeader, "from")(7),
        MqttSubAckPayload([]),
    )
    assert doEncode(channel, message) == bytes([0x42, 0x02, 0x00, 0x07])


def test_encodes_suback_with_grants() -> None:
    channel = Channel()
    message = MqttSubAckMessage(
        MqttFixedHeader(MqttMessageType.SUBACK, False, MqttQoS.AT_MOST_ONCE, False, 0),
        getattr(MqttMessageIdVariableHeader, "from")(10),
        MqttSubAckPayload([1, 2, 128]),
    )
    assert doEncode(channel, message) == bytes([0x90, 0x05, 0x00, 0x0A, 0x01, 0x02, 0x80])


def test_granted_qos_levels_above_two_become_failure() -> None:
    assert MqttSubAckPayload([1, 3, 128]).grantedQoSLevels() == [1, 128, 128]


def test_encode_and_decode_round_trip() -> None:
    """A message this broker sends comes back through the decoder unchanged."""
    channel = Channel()
    from fastbee.app.mqtt.codec.mqtt_message import ByteBuf
    from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttPublishVariableHeader

    original = newMessage(
        MqttFixedHeader(MqttMessageType.PUBLISH, False, MqttQoS.AT_LEAST_ONCE, True, 0),
        MqttPublishVariableHeader("/1/dev01/function/get", 0x1234),
        ByteBuf(b'{"id":"light","value":1}'),
    )
    wire = doEncode(channel, original)
    decoded = MqttDecoder().feed(channel, wire)[0]
    assert decoded.variableHeader().topicName == "/1/dev01/function/get"
    assert decoded.variableHeader().packetId == 0x1234
    assert decoded.payload().getBytes() == b'{"id":"light","value":1}'
    assert decoded.fixedHeader().isRetain is True
    assert decoded.fixedHeader().qosLevel == MqttQoS.AT_LEAST_ONCE
    assert doEncode(channel, decoded) == wire


def test_retained_delivery_of_the_retain_map_payload_shape() -> None:
    """RetainMsgManager stores a zero-filled array of the payload's length — the Java bug the
    later subscriber's message carries."""
    from fastbee.app.mqtt.codec.mqtt_message import ByteBuf
    from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttPublishVariableHeader
    from fastbee.app.mqtt.manager.retain_msg_manager import RetainMsgManager

    publish = newMessage(
        MqttFixedHeader(MqttMessageType.PUBLISH, False, MqttQoS.AT_MOST_ONCE, True, 0),
        MqttPublishVariableHeader("/a/b", -1),
        ByteBuf(b"hello"),
    )
    RetainMsgManager.pushMessage(publish)
    stored = RetainMsgManager.getRetain("/a/b")
    assert stored is not None
    assert stored.qos == 0
    assert bytes(stored.message) == b"\x00\x00\x00\x00\x00"
    # an empty payload clears the retention
    empty = newMessage(
        MqttFixedHeader(MqttMessageType.PUBLISH, False, MqttQoS.AT_MOST_ONCE, True, 0),
        MqttPublishVariableHeader("/a/b", -1),
        ByteBuf(b""),
    )
    RetainMsgManager.pushMessage(empty)
    assert RetainMsgManager.getRetain("/a/b") is None


# ---------------------------------------------------------------- the search of a publish topic


def test_search_topic_lists_the_exact_and_the_wildcards() -> None:
    assert TopicsUtils.searchTopic("/a/b") == [
        "/a/b", "#", "/#", "/a/#", "/+/b", "+/+/+", "/a/+", "+/+/b", "/+/+", "+/a/+", "+/a/b",
    ]


def test_valid_topic_filter() -> None:
    assert TopicsUtils.validTopicFilter(["/a/b", "/+/+/post", "/a/#"])
    assert not TopicsUtils.validTopicFilter(["#", "+", "/a/", "a/b", "/a/#/b", "/a/++/b", "/a/b/#/c"])


def test_match_topic() -> None:
    """The wildcards sit in the TOPIC argument of matchTopic (the search of a stored message),
    not the filter: a wildcard-free topic only ever equals the filter."""
    assert TopicsUtils.matchTopic("/a/b", "/a/b")
    assert not TopicsUtils.matchTopic("/a/b", "/a/c")
    assert not TopicsUtils.matchTopic("/a/b/c", "/+/b/c")  # no wildcard in the topic: equality only
    assert TopicsUtils.matchTopic("#", "/a/b")
    assert TopicsUtils.matchTopic("/a/#", "/a/b")
    assert TopicsUtils.matchTopic("/a/+", "/a/b")
    assert not TopicsUtils.matchTopic("/a/b/c", "/a/#")


def test_is_valid_publish_topic_name() -> None:
    assert isValidPublishTopicName("/a/b")
    assert not isValidPublishTopicName("/a/+")
    assert not isValidPublishTopicName("#")


def test_decoder_defaults_are_netty_s() -> None:
    decoder = MqttDecoder()
    assert decoder.maxBytesInMessage == DEFAULT_MAX_BYTES_IN_MESSAGE == 8092
    assert decoder.maxClientIdLength == DEFAULT_MAX_CLIENT_ID_LENGTH == 23


def test_decoder_rejects_a_non_positive_limit() -> None:
    with pytest.raises(ValueError):
        MqttDecoder(maxBytesInMessage=0)
