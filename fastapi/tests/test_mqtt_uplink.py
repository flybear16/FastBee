"""The pure parts of unit R2: the JSON protocol's encode and decode, the ThingsModelSimpleItem
serialization fastjson2 makes of the getters, the status JSON strings, the topic parsing the
uplink switch reads, the TSLV cache key, ModbusCode, and the simulate-path switch."""

from __future__ import annotations

import datetime as dt

import pytest

from fastbee.app.common.core.mq.message.device_data import DeviceData
from fastbee.app.common.core.mq.message.device_down_message import DeviceDownMessage
from fastbee.app.common.core.protocol.modbus.modbus_code import ModbusCode, getDes, getInstance
from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.common.core.thingsModel.things_model_simple_item import (
    ThingsModelSimpleItem,
    fastjson_items_text,
)
from fastbee.app.common.utils.gateway.mq.topics_utils import TopicsUtils
from fastbee.app.json.json_protocol_service import JsonProtocolService
from fastbee.app.mqtt.service.impl.mqtt_message_publish_impl import MqttMessagePublishImpl
from fastbee.app.mqttclient.pub_mqtt_client import MqttException
from fastbee.web.errors import ServiceException

# ---------------------------------------------------------------- encode


class _DownMessage:
    """The two attributes encode reads of the downMessage."""

    def __init__(self, body) -> None:
        self.body = body


def _data(body) -> DeviceData:
    return DeviceData(downMessage=DeviceDownMessage(body=body, serialNumber="D1ELV3A5TOJS"))


def test_encode_single_entry_is_a_one_item_array():
    text = JsonProtocolService().encode(_data({"switch": True}), None).decode("utf-8")
    # ValueItem fields alphabetical, nulls left out: id, remark, value
    assert text == '[{"id":"switch","remark":"","value":"true"}]'


def test_encode_last_entry_wins():
    # the Java loop keeps setting the same ValueItem: the last entry of the map is published
    text = JsonProtocolService().encode(_data({"gear": 3, "switch": False}), None).decode("utf-8")
    assert text == '[{"id":"switch","remark":"","value":"false"}]'


def test_encode_string_and_number_values():
    text = JsonProtocolService().encode(_data({"message": "hello"}), None).decode("utf-8")
    assert text == '[{"id":"message","remark":"","value":"hello"}]'
    text = JsonProtocolService().encode(_data({"brightness": 0}), None).decode("utf-8")
    assert text == '[{"id":"brightness","remark":"","value":"0"}]'


def test_encode_failure_answers_null():
    data = _data(None)
    data.downMessage = None
    assert JsonProtocolService().encode(data, None) is None


# ---------------------------------------------------------------- decode


def test_decode_reads_the_array_and_stamps_the_time():
    service = JsonProtocolService()
    report = service.decode(DeviceData(data=b'[{"id":"temperature","value":"26.5"}]'), None)
    items = report.valuesInput.thingsModelValueRemarkItem
    assert [item.id for item in items] == ["temperature"]
    assert items[0].value == "26.5"
    assert isinstance(items[0].ts, dt.datetime)


def test_decode_bad_text_is_the_parse_exception():
    with pytest.raises(ServiceException) as raised:
        JsonProtocolService().decode(DeviceData(data=b"oops"), None)
    assert "数据解析异常" in raised.value.message or "Data parsing exception" in raised.value.message


def test_decode_empty_text_is_a_null_array_then_the_npe_of_the_loop():
    # JSON.parseArray("") answers null and the for over it NPEs, wrapped as the parse exception
    with pytest.raises(ServiceException):
        JsonProtocolService().decode(DeviceData(data=b""), None)


# ---------------------------------------------------------------- the model's JSON


def test_simple_item_json_is_the_getters_alphabetical_without_nulls():
    # an item nobody stamped has a null ts, which fastjson2 leaves out: the shadow branch's
    # push and the property publishes of the oracle carry no ts
    item = ThingsModelSimpleItem("temperature", "26.5", "")
    assert fastjson_items_text([item]) == '[{"bit":false,"id":"temperature","remark":"","value":"26.5"}]'


def test_simple_item_setter_stamps_a_null_and_the_getter_only_reads():
    item = ThingsModelSimpleItem("temperature", "26.5", "")
    assert item.getTs() is None
    before = dt.datetime.now()
    item.setTs(None)
    assert isinstance(item.getTs(), dt.datetime) and item.getTs() >= before
    stamped = dt.datetime(2026, 12, 25, 13, 30, 5)
    item.setTs(stamped)
    assert item.getTs() == stamped


def test_simple_item_json_keeps_every_filled_field():
    item = ThingsModelSimpleItem("light", "1", "note")
    item.timestamp = "abc"
    item.slaveId = 2
    item.isBit = True
    item.ts = dt.datetime(2026, 12, 25, 13, 30, 5)
    assert fastjson_items_text([item]) == (
        '[{"bit":true,"id":"light","remark":"note","slaveId":2,'
        '"timestamp":"abc","ts":"2026-12-25 13:30:05","value":"1"}]'
    )


def test_simple_item_json_of_an_empty_list():
    assert fastjson_items_text([]) == "[]"


def test_simple_item_json_formats_ts_by_the_pattern():
    item = ThingsModelSimpleItem("switch", "true", "")
    item.ts = dt.datetime(2026, 12, 25, 13, 30, 5)
    assert '"ts":"2026-12-25 13:30:05"' in fastjson_items_text([item])


# ---------------------------------------------------------------- the status publishes


class _RecordingClient:
    """The publish calls the client receives, with the topic, payload, qos and retain."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def publish(self, qos: int, retained: bool, topic: str, push_message: str) -> None:  # noqa: A002
        self.calls.append((qos, retained, topic, push_message))

    def publish_bytes(self, message: bytes, topic: str, retained: bool, qos: int) -> None:
        self.calls.append((qos, retained, topic, message.decode("utf-8")))


def _bare_impl(client: _RecordingClient) -> MqttMessagePublishImpl:
    impl = MqttMessagePublishImpl.__new__(MqttMessagePublishImpl)  # no bean wiring in a unit test
    impl.mqttClient = impl.pubMqttClient = client
    impl.topicsUtils = TopicsUtils()
    return impl


def test_publish_status_json_and_topic():
    client = _RecordingClient()
    _bare_impl(client).publishStatus(41, "D1ELV3A5TOJS", 3, 1, -51)
    assert client.calls == [(1, False, "/41/D1ELV3A5TOJS/status/post", '{"status":3,"isShadow":1,"rssi":-51}')]


def test_publish_info_empty_payload():
    client = _RecordingClient()
    _bare_impl(client).publishInfo(41, "D1ELV3A5TOJS")
    assert client.calls == [(1, False, "/41/D1ELV3A5TOJS/info/get", "")]


def test_publish_ntp_json_is_bean_order_with_two_clocks():
    client = _RecordingClient()
    bo = type("Bo", (), {"message": '{"deviceSendTime":123}', "productId": 41, "serialNumber": "SN"})()
    _bare_impl(client).publishNtp(bo)
    qos, retained, topic, payload = client.calls[0]
    assert (qos, retained, topic) == (1, False, "/41/SN/ntp/get")
    assert payload.startswith('{"deviceSendTime":123,"serverRecvTime":')
    assert '"serverSendTime":' in payload
    assert payload.count(":") == 3


def test_publish_property_is_retained_function_get():
    client = _RecordingClient()
    items = [ThingsModelSimpleItem("switch", "true", "")]
    _bare_impl(client).publishProperty(41, "SN", items, 0)
    qos, retained, topic, payload = client.calls[0]
    assert (qos, retained, topic) == (1, True, "/41/SN/function/get")
    assert '"id":"switch"' in payload


def test_publish_property_null_list_publishes_the_empty_payload():
    client = _RecordingClient()
    _bare_impl(client).publishProperty(41, "SN", None, 0)
    assert client.calls == [(1, True, "/41/SN/function/get", "")]


def test_push_device_status_is_qos0_with_the_device_numbers():
    client = _RecordingClient()
    device = type("Device", (), {"productId": 41, "serialNumber": "SN", "isShadow": 1, "rssi": -51})()
    status = type("Status", (), {"type": 3})()
    _bare_impl(client).pushDeviceStatus(device, status)
    assert client.calls == [(0, False, "/41/SN/status/post", '{"status":3,"isShadow":1,"rssi":-51}')]


def test_push_device_status_null_numbers_read_null():
    client = _RecordingClient()
    device = type("Device", (), {"productId": 41, "serialNumber": "SN", "isShadow": None, "rssi": None})()
    status = type("Status", (), {"type": 4})()
    _bare_impl(client).pushDeviceStatus(device, status)
    assert client.calls[0][3] == '{"status":4,"isShadow":null,"rssi":null}'


def test_build_topic_of_the_sentinel_ids():
    utils = TopicsUtils()
    from fastbee.app.common.enums.topic_type import TopicType

    assert utils.buildTopic(-1, "SN", TopicType.STATUS_POST) == "/+/SN/status/post"
    assert utils.buildTopic(0, None, TopicType.STATUS_POST) == "/+/+/status/post"


# ---------------------------------------------------------------- topics and keys


def test_uplink_topic_parsing():
    utils = TopicsUtils()
    topic = "/41/D1ELV3A5TOJS/property/post"
    assert utils.parseTopicName(topic) == "property"
    assert utils.parseTopicName4("/41/SN/property/get/simulate") == "get"
    # split[2] is the device number on a real uplink topic, not the model: the Java index
    # quirk mirrored (ThingsModelType.getType then reads an unknown name)
    assert utils.getThingsModel(topic) == "D1ELV3A5TOJS"
    assert utils.parseSerialNumber(topic) == "D1ELV3A5TOJS"


def test_tslv_cache_key_uppercases_the_device_number():
    assert RedisKeyBuilder.buildTSLVCacheKey(41, "d1elv3a5tojs") == "TSLV:41_D1ELV3A5TOJS"


# ---------------------------------------------------------------- ModbusCode


def test_modbus_code_constants_and_lookup():
    assert getInstance(0x01) is ModbusCode.Read01
    assert getInstance(0x06) is ModbusCode.Write06
    assert getDes(0x05) == "写单个线圈(读写位模式)"
    assert getDes(0x7F) == "UNKOWN"
    with pytest.raises(ServiceException):
        getInstance(0x7F)


# ---------------------------------------------------------------- MqttException


def test_mqtt_exception_message_is_the_catalog_text():
    assert str(MqttException(32104)) == "Client is not connected"
    assert str(MqttException(32103)) == "Unable to connect to server"


# ---------------------------------------------------------------- the simulate switch


class _StubHandler:
    """The switch over the topic's 4th segment, with the collaborators recorded."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.published: list = []
        self.topicsUtils = TopicsUtils()
        self.dataHandler = self
        self.messagePublish = self

    def reportData(self, bo) -> None:  # noqa: N802, A002
        self.calls.append(("reportData", bo.type, bo.isShadow, bo.isRuleEngine, bo.productId, bo.serialNumber))

    def reportEvent(self, bo) -> None:  # noqa: N802, A002
        self.calls.append(("reportEvent", bo.type, bo.isRuleEngine))

    def reportDevice(self, bo) -> None:  # noqa: N802, A002
        self.calls.append(("reportDevice", bo.productId))

    def publishNtp(self, bo) -> None:  # noqa: N802, A002
        self.calls.append(("publishNtp", bo.message))

    def sendFunctionMessage(self, bo) -> None:  # noqa: N802, A002
        self.calls.append(("sendFunctionMessage", bo.serialNumber))

    def _run(self, topic: str):
        from fastbee.app.mq.service.impl.device_other_msg_handler import DeviceOtherMsgHandler

        handler = DeviceOtherMsgHandler.__new__(DeviceOtherMsgHandler)
        handler.topicsUtils, handler.dataHandler, handler.messagePublish = self.topicsUtils, self, self
        bo = type(
            "Bo", (), {"topicName": topic, "serialNumber": "SN", "data": b'[{"id":"switch","value":"1"}]'}
        )()
        handler.messageHandler(bo)


def test_simulate_property_get_does_nothing():
    stub = _StubHandler()
    stub._run("/41/SN/property/get/simulate")
    assert stub.calls == []


def test_simulate_function_branch_reports_type2_online():
    stub = _StubHandler()
    stub._run("/41/SN/function/post")
    assert stub.calls == [("reportData", 2, False, True, 41, "SN")]


def test_simulate_event_branch_reports_the_event():
    stub = _StubHandler()
    stub._run("/41/SN/event/post")
    assert stub.calls == [("reportEvent", 3, True)]


def test_simulate_ntp_branch_publishes_the_clock():
    stub = _StubHandler()
    stub._run("/41/SN/ntp/post")
    assert stub.calls == [("publishNtp", '[{"id":"switch","value":"1"}]')]


def test_simulate_offline_branches_are_shadow():
    stub = _StubHandler()
    stub._run("/41/SN/property-offline/post")
    assert stub.calls == [("reportData", 1, True, False, 41, "SN")]
    stub = _StubHandler()
    stub._run("/41/SN/function-offline/post")
    assert stub.calls == [("reportData", 2, True, False, 41, "SN")]


def test_simulate_property_online_is_ignored_and_function_online_get_sends():
    stub = _StubHandler()
    stub._run("/41/SN/property-online/post")
    assert stub.calls == []
    stub = _StubHandler()
    stub._run("/41/SN/function-online/get")
    assert stub.calls == [("sendFunctionMessage", "SN")]


def test_simulate_info_branch_reports_the_device():
    stub = _StubHandler()
    stub._run("/41/SN/info/post")
    assert stub.calls == [("reportDevice", 41)]


def test_fun_value_reads_the_json_boolean_like_java():
    # bo.getValue().get(identifier).toString(): true reads "true", not the Python True
    from fastbee.app.mqtt.service.impl.mqtt_message_publish_impl import _fun_value

    bo = type("Bo", (), {"value": {"switch": True}, "identifier": "switch"})()
    assert _fun_value(bo) == "true"
    bo = type("Bo", (), {"value": {"gear": 3, "switch": False}, "identifier": "switch"})()
    assert _fun_value(bo) == "false"
    bo = type("Bo", (), {"value": {"message": "hello"}, "identifier": "message"})()
    assert _fun_value(bo) == "hello"
