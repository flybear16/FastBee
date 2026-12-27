"""The three python-only endpoints fastbee-app calls (module fastbee-port/python-only):
thingsModelValue on the existing DeviceController, and the firmware / alert-log domains.
The Java oracle has no such routes, so the pipeline runs against stand-in services and the
assertions are the response shapes the APP reads (AjaxResult data, TableDataInfo rows/total,
a numeric firmware version)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from fastbee.server import wire
from fastbee.settings import Settings
from fastbee.web import container
from fastbee.web.dispatch import Application
from tests.test_dispatch import (
    StubSessions,
    call,  # the ASGI-scope request helper and StubSessions live there
)


@pytest.fixture(scope="module")
def application() -> Application:
    wired = wire(Settings())
    container.register(
        "com.fastbee.iot.service.IDeviceService",
        SimpleNamespace(
            selectThingsModelValueByDeviceId=lambda deviceId: [
                {"id": "temperature", "value": "22.5", "shadow": "22.5", "name": "空气温度"}
            ]
        ),
    )
    container.register(
        "com.fastbee.data.acl.IotDataAccessGuard", SimpleNamespace(assertDeviceAccessible=lambda deviceId: None)
    )
    container.register(
        "com.fastbee.iot.service.IFirmwareService",
        SimpleNamespace(
            selectFirmwareList=lambda firmware: [
                {"firmwareId": 1, "firmwareName": "标准固件", "version": 1.2, "filePath": "/profile/firmware/1.bin"}
            ],
            selectLatestFirmwareByDeviceId=lambda deviceId: (
                {"firmwareId": 1, "firmwareName": "标准固件", "version": 1.2, "filePath": "/profile/firmware/1.bin"}
                if deviceId == 108
                else None
            ),
            insertFirmware=lambda firmware: 1,
        ),
    )
    container.register(
        "com.fastbee.iot.service.IAlertLogService",
        SimpleNamespace(
            selectAlertLogList=lambda alertLog: [{"alertName": "温度过高", "alertLevel": 3, "serialNumber": "D1ELV3A5TOJS"}],
            insertAlertLog=lambda alertLog: 1,
        ),
    )
    return Application(wired.settings, StubSessions(), port=8091, signatures=wired.signatures)


AUTH = {"Authorization": "Bearer stub-token"}


def body(payload: bytes) -> dict:
    return json.loads(payload)


def test_things_model_value_returns_the_cached_items(application):
    status, _, payload = call(application, "GET", "/iot/device/thingsModelValue/108", headers=list(AUTH.items()))
    assert status == 200
    data = body(payload)
    assert data["code"] == 200
    assert data["data"][0]["id"] == "temperature"


def test_get_latest_firmware_reports_a_numeric_version(application):
    status, _, payload = call(application, "GET", "/iot/firmware/getLatest/108", headers=list(AUTH.items()))
    assert status == 200
    data = body(payload)["data"]
    assert isinstance(data["version"], (int, float))
    assert data["firmwareName"] == "标准固件"
    assert data["filePath"] == "/profile/firmware/1.bin"


def test_get_latest_firmware_without_one_answers_null_data(application):
    status, _, payload = call(application, "GET", "/iot/firmware/getLatest/999", headers=list(AUTH.items()))
    assert status == 200
    # AjaxResult omits a null data key; the APP's `response.data || {}` handles undefined the same.
    assert body(payload).get("data") is None


def test_firmware_list_is_a_table(application):
    status, _, payload = call(application, "GET", "/iot/firmware/list", headers=list(AUTH.items()))
    assert status == 200
    data = body(payload)
    assert data["code"] == 200
    assert data["total"] == 1
    assert data["rows"][0]["version"] == 1.2


def test_firmware_add_accepts_the_body(application):
    payload = json.dumps({"firmwareName": "新固件", "productId": 41, "version": 2.0, "filePath": "/profile/2.bin"})
    status, _, raw = call(
        application, "POST", "/iot/firmware", headers=[*AUTH.items(), ("Content-Type", "application/json")],
        body=payload.encode(),
    )
    assert status == 200
    assert body(raw)["code"] == 200


def test_alert_log_list_is_a_table(application):
    status, _, payload = call(application, "GET", "/iot/alertLog/list", headers=list(AUTH.items()))
    assert status == 200
    data = body(payload)
    assert data["code"] == 200
    assert data["rows"][0]["alertName"] == "温度过高"


def test_alert_log_add_accepts_the_body(application):
    payload = json.dumps({"alertName": "湿度异常", "alertLevel": 2, "serialNumber": "D1ELV3A5TOJS", "content": "越限"})
    status, _, raw = call(
        application, "POST", "/iot/alertLog", headers=[*AUTH.items(), ("Content-Type", "application/json")],
        body=payload.encode(),
    )
    assert status == 200
    assert body(raw)["code"] == 200


def test_alert_rule_list_is_a_table(application):
    container.register(
        "com.fastbee.iot.service.IAlertRuleService",
        SimpleNamespace(
            selectAlertRuleList=lambda rule: [
                {"alertName": "温度过高", "identifier": "temperature", "operator": ">", "thresholdValue": "50"}
            ]
        ),
    )
    status, _, payload = call(application, "GET", "/iot/alertRule/list", headers=list(AUTH.items()))
    assert status == 200
    data = body(payload)
    assert data["code"] == 200
    assert data["rows"][0]["identifier"] == "temperature"


def test_the_alert_engine_fires_once_and_stays_silent():
    """上报值越过阈值:写一条告警日志、发一条 MQTT、进入静默;静默期内再次上报不再动作。"""
    from types import SimpleNamespace as NS

    from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
    from fastbee.app.iot.service.impl.alert_rule_service_impl import AlertRuleServiceImpl

    service = AlertRuleServiceImpl.__new__(AlertRuleServiceImpl)  # 注入依赖,不走取 bean 的构造器
    fired = []
    rules = [NS(alertRuleId=7, alertName="温度过高", alertLevel=3, productId=41, identifier="temperature",
                operator=">", thresholdValue="50", silenceSeconds=3600, content="温度 {value} 超标")]
    service.alertRuleMapper = NS(
        selectEnabledAlertRulesByProductId=lambda productId: rules,
        insertAlertLog=lambda alertLog: fired.append(("log", alertLog)) or 1,
    )
    service.alertLogMapper = service.alertRuleMapper
    service.redisCache = NS(containsKey=lambda key: len(fired) > 0, setCacheObject=lambda *a, **k: None)
    service.mqttClient = NS(publish=lambda *a, **k: fired.append(("mqtt", a[2])))

    def item(value):
        entry = ThingsModelSimpleItem()
        entry.id, entry.value = "temperature", value
        return entry

    service.checkReport("D1ELV3A5TOJS", 41, "温湿度开关", [item("52")])
    service.checkReport("D1ELV3A5TOJS", 41, "温湿度开关", [item("53")])  # 静默期内
    kinds = [kind for kind, _ in fired]
    assert kinds == ["log", "mqtt"]
    log = fired[0][1]
    assert log.serialNumber == "D1ELV3A5TOJS" and log.alertLevel == 3 and log.processStatus == 2
    assert log.content == "温度 52 超标"
    assert fired[1][1] == "/41/D1ELV3A5TOJS/alert/post"


def test_the_alert_engine_skips_silent_and_nonnumeric_values():
    from types import SimpleNamespace as NS

    from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
    from fastbee.app.iot.service.impl.alert_rule_service_impl import AlertRuleServiceImpl

    service = AlertRuleServiceImpl.__new__(AlertRuleServiceImpl)  # 注入依赖,不走取 bean 的构造器
    fired = []
    rules = [
        NS(alertRuleId=1, alertName="未知操作符", alertLevel=1, productId=41, identifier="a", operator="!=", thresholdValue="1", silenceSeconds=60, content=None),
        NS(alertRuleId=2, alertName="文本值", alertLevel=1, productId=41, identifier="message", operator=">", thresholdValue="1", silenceSeconds=60, content=None),
        NS(alertRuleId=3, alertName="未命中", alertLevel=1, productId=41, identifier="temperature", operator="<", thresholdValue="10", silenceSeconds=60, content=None),
    ]
    service.alertRuleMapper = NS(
        selectEnabledAlertRulesByProductId=lambda productId: rules,
        insertAlertLog=lambda alertLog: fired.append("log") or 1,
    )
    service.alertLogMapper = service.alertRuleMapper
    service.redisCache = NS(containsKey=lambda key: False, setCacheObject=lambda *a, **k: None)
    service.mqttClient = NS(publish=lambda *a, **k: fired.append("mqtt"))

    def item(identifier, value):
        entry = ThingsModelSimpleItem()
        entry.id, entry.value = identifier, value
        return entry

    service.checkReport("SN", 41, None, [item("a", "2"), item("message", "hello"), item("temperature", "22.5")])
    assert fired == []


def test_the_alert_engine_survives_a_mapper_failure():
    from types import SimpleNamespace as NS

    from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
    from fastbee.app.iot.service.impl.alert_rule_service_impl import AlertRuleServiceImpl

    service = AlertRuleServiceImpl.__new__(AlertRuleServiceImpl)
    service.alertRuleMapper = NS(selectEnabledAlertRulesByProductId=lambda productId: (_ for _ in ()).throw(RuntimeError("db down")))
    service.redisCache = NS(containsKey=lambda key: False, setCacheObject=lambda *a, **k: None)
    service.mqttClient = NS(publish=lambda *a, **k: None)

    entry = ThingsModelSimpleItem()
    entry.id, entry.value = "temperature", "52"
    service.checkReport("SN", 41, None, [entry])  # 不外抛:告警失败不影响上报主流程
