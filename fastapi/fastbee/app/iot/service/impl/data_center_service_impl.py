"""com.fastbee.iot.service.impl.DataCenterServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/DataCenterServiceImpl.java):
数据中心: the device history read across the property, function and event logs, and the
things-model invocation counts."""

from __future__ import annotations

from datetime import datetime

import fastbee.fastjson as fastjson
from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.device_log import DeviceLog
from fastbee.web import container


class DataCenterServiceImpl:
    def __init__(self) -> None:
        self.deviceLogService = container.bean("com.fastbee.iot.service.IDeviceLogService")
        self.functionLogService = container.bean("com.fastbee.iot.service.IFunctionLogService")
        self.logService = container.bean("com.fastbee.iot.tsdb.service.ILogService")
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")

    def deviceHistory(self, deviceHistoryParam) -> list:  # noqa: N802
        result_list: list = []
        identifier_vo_list: list = []
        if not deviceHistoryParam.identifierList:
            for things_model in self.deviceService.listThingsModel(deviceHistoryParam.deviceId):
                identifier_vo = _IdentifierVO()
                identifier_vo.identifier = things_model.id
                identifier_vo.type = things_model.type
                identifier_vo_list.append(identifier_vo)
        else:
            identifier_vo_list = deviceHistoryParam.identifierList
        if not identifier_vo_list:
            return result_list
        deviceHistoryParam.identifierList = identifier_vo_list
        history_model_list = self.queryDeviceHistory(deviceHistoryParam)
        history_model_list.sort(key=_time_key)
        return self._handle_data([vo.identifier for vo in identifier_vo_list], history_model_list)

    def queryDeviceHistory(self, deviceHistoryParam) -> list:  # noqa: N802
        history_model_list: list = []
        identifier_vo_list = deviceHistoryParam.identifierList
        property_list = [vo.identifier for vo in identifier_vo_list if _int(vo.type) == 1]
        if property_list:
            device_log = DeviceLog()
            device_log.identityList = property_list
            device_log.serialNumber = deviceHistoryParam.serialNumber
            device_log.beginTime = deviceHistoryParam.beginTime
            device_log.endTime = deviceHistoryParam.endTime
            history_model_list += self.deviceLogService.listHistory(device_log)
        function_list = [vo.identifier for vo in identifier_vo_list if _int(vo.type) == 2]
        if function_list:
            from fastbee.app.iot.model.function_log_vo import FunctionLogVO

            function_log_vo = FunctionLogVO()
            function_log_vo.identifyList = function_list
            function_log_vo.serialNumber = deviceHistoryParam.serialNumber
            function_log_vo.beginTime = date_utils.dateTime(
                date_utils.YY_MM_DD_HH_MM_SS, deviceHistoryParam.beginTime
            )
            function_log_vo.endTime = date_utils.dateTime(
                date_utils.YY_MM_DD_HH_MM_SS, deviceHistoryParam.endTime
            )
            history_model_list += self.functionLogService.listHistory(function_log_vo)
        event_list = [vo.identifier for vo in identifier_vo_list if _int(vo.type) == 3]
        if event_list:
            event_log = DeviceLog()
            event_log.identityList = event_list
            event_log.serialNumber = deviceHistoryParam.serialNumber
            event_log.beginTime = deviceHistoryParam.beginTime
            event_log.endTime = deviceHistoryParam.endTime
            history_model_list += self.logService.listHistory(event_log)
        return history_model_list

    def countThingsModelInvoke(self, dataCenterParam) -> list:  # noqa: N802
        result_list: list = []
        result_list += self.deviceLogService.countThingsModelInvoke(dataCenterParam)
        result_list += self.functionLogService.countThingsModelInvoke(dataCenterParam)
        return result_list

    def _handle_data(self, identifier_list: list, history_model_list: list) -> list:
        """The history rows grouped by time (a LinkedHashMap keeps the sort order), one JSON
        object per moment with every identifier's value, null where the moment has none."""
        result_list: list = []
        if not history_model_list:
            return result_list
        grouped: dict[datetime, list] = {}
        for model in history_model_list:
            grouped.setdefault(model.time, []).append(model)
        for moment, value in grouped.items():
            json_object = fastjson.JSONObject()
            by_identify = {}
            for model in value:
                by_identify[model.identify] = model  # toMap: (o, n) -> n keeps the last
            json_object_list = []
            for identifier in identifier_list:
                entry = fastjson.JSONObject()
                history_model = by_identify.get(identifier)
                if history_model is not None:
                    entry[history_model.identify] = history_model.value
                else:
                    entry[identifier] = None
                json_object_list.append(entry)
            json_object[date_utils.parseDateToStr(date_utils.YYYY_MM_DD_HH_MM_SS, moment)] = json_object_list
            result_list.append(json_object)
        return result_list


class _IdentifierVO:
    """DeviceHistoryParam.IdentifierVO, the request's own nested type."""

    def __init__(self) -> None:
        self.identifier = None
        self.type = None


def _time_key(model):
    return model.time


def _int(value: int | None) -> int:
    if value is None:  # 1 == t.getType() unboxes
        from fastbee.web.errors import NullPointerException

        raise NullPointerException(None)
    return value
