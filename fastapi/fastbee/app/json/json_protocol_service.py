"""com.fastbee.json.JsonProtocolService (springboot/fastbee-protocol/fastbee-protocol-collect/src/main/java/com/fastbee/json/JsonProtocolService.java):
the built-in JSONArray解析协议 — the uplink array into ThingsModelSimpleItem values, and the
downlink body into the one-item array the encode writes."""

from __future__ import annotations

import logging

import fastbee.fastjson as fastjson
from fastbee.web.errors import ServiceException
from fastbee.web.i18n import message

log = logging.getLogger("fastbee.JsonProtocolService")


class JsonProtocolService:
    def __init__(self) -> None:
        pass

    def decode(self, deviceData, clientId: str | None):
        """decode: the payload's UTF-8 text as a ThingsModelSimpleItem array, every item stamped
        with the platform time; anything unreadable is the protocol parse exception."""
        from fastbee.app.common.core.mq.device_report import DeviceReport
        from fastbee.app.common.core.thingsModel.things_model_values_input import ThingsModelValuesInput

        try:
            reportMessage = DeviceReport()
            # bytep[] 转String
            data = bytes(deviceData.data or b"").decode("utf-8")
            from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem

            values = fastjson.parse_array(data, ThingsModelSimpleItem)
            # 上报数据时间
            from fastbee.app.common.utils import date_utils

            for value in values:  # a null array NPEs here, as the Java for does
                value.setTs(date_utils.getNowDate())
            valuesInput = ThingsModelValuesInput()  # noqa: N806
            # setThingsModelValueRemarkItem(list) of the Java class writes thingsModelSimpleItem
            valuesInput.thingsModelSimpleItem = values
            reportMessage.valuesInput = valuesInput
            reportMessage.clientId = clientId
            reportMessage.serialNumber = clientId
            return reportMessage
        except Exception as e:  # noqa: BLE001 -- catch (Exception e) of the decode
            raise ServiceException(message("protocol.data.parse.exception", _render(e))) from e

    def encode(self, message, clientId: str | None) -> bytes | None:  # noqa: A002
        """encode: the body map walked into ONE ValueItem (the last entry wins, the loop keeps
        setting the same object), as the single item of an array."""
        from fastbee.app.iot.model.ThingsModels.value_item import ValueItem

        try:
            body = message.downMessage.body
            valueItem = ValueItem()
            for key, value in (body or {}).items():
                valueItem.id = key
                valueItem.value = _string_of(value)
                valueItem.remark = ""
            text = "[" + fastjson.dumps(valueItem, class_names=False) + "]"
            return text.encode("utf-8")
        except Exception:  # noqa: BLE001
            log.error(
                "=>指令编码异常,device=%s,data=%s",
                message.serialNumber,
                message.downMessage.body if message.downMessage is not None else None,
            )
            return None


def _string_of(value) -> str:
    """entry.getValue() + "": String.valueOf of the JSON value, null is the text 'null'."""
    from fastbee.web.text import java_str

    return java_str(value)


def _render(error: Exception) -> str:
    """MessageUtils.message(.., e): the {0} of the pattern is the exception's toString."""
    text = str(error)
    return f"{type(error).__name__}: {text}" if text else type(error).__name__
