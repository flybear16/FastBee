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
