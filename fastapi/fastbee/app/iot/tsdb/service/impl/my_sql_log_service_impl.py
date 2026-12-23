"""com.fastbee.iot.tsdb.service.impl.MySqlLogServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/tsdb/service/impl/MySqlLogServiceImpl.java):
设备日志 kept in MySQL.  The other three ILogService beans (TDengine, IoTDB, Influx) are
built only when their datasource is enabled, and none is, so by type this is the ILogService;
services inject it under its own class name."""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.device import Device
from fastbee.app.iot.domain.device_log import DeviceLog
from fastbee.app.iot.domain.event_log import EventLog
from fastbee.app.iot.model.data_center_param import DataCenterParam
from fastbee.app.iot.tsdb.model.td_log_dto import TdLogDto
from fastbee.web import container
from fastbee.web.errors import JavaError, NullPointerException
from fastbee.web.jackson_reader import _sdf_parse, _SdfError
from fastbee.web.text import java_str

EVENT_LOG_TYPES = (3, 5, 6, 8)


class MySqlLogServiceImpl:
    def __init__(self) -> None:
        self.deviceLogMapper = container.bean("com.fastbee.iot.mapper.DeviceLogMapper")
        self.eventLogMapper = container.bean("com.fastbee.iot.mapper.EventLogMapper")

    def createSTable(self, database: str | None) -> int:  # noqa: N802
        return 0

    def saveDeviceLog(self, deviceLog: DeviceLog) -> int:  # noqa: N802
        if deviceLog.logType is None:  # getLogType() == 3 unboxes it
            raise NullPointerException(None)
        if deviceLog.logType in EVENT_LOG_TYPES:
            event = EventLog()
            event.deviceId = deviceLog.deviceId
            event.deviceName = deviceLog.deviceName
            event.serialNumber = deviceLog.serialNumber
            event.isMonitor = 0
            event.userId = deviceLog.tenantId
            event.userName = deviceLog.tenantName
            event.tenantId = deviceLog.tenantId
            event.tenantName = deviceLog.tenantName
            event.createTime = date_utils.getNowDate()
            event.createBy = deviceLog.createBy
            event.mode = 3  # 日志模式 1=影子模式，2=在线模式，3=其他
            event.logValue = deviceLog.logValue
            event.remark = deviceLog.remark
            event.identify = deviceLog.identify
            event.logType = deviceLog.logType
            return self.eventLogMapper.insertEventLog(event)
        return self.deviceLogMapper.insertDeviceLog(deviceLog)

    def saveBatch(self, dto: TdLogDto) -> int:  # noqa: N802
        if dto.list is None:  # the for over a null list
            raise NullPointerException(None)
        ret = 0
        for deviceLog in dto.list:
            ret += self.saveDeviceLog(deviceLog)
        return ret

    def deleteDeviceLogByDeviceNumber(self, deviceNumber: str | None) -> int:  # noqa: N802
        return self.deviceLogMapper.deleteDeviceLogByDeviceNumber(deviceNumber)

    def selectCategoryLogCount(self, device: Device) -> Any:  # noqa: N802
        return self.deviceLogMapper.selectCategoryLogCount(device)

    def selectMonitorList(self, deviceLog: DeviceLog) -> list:  # noqa: N802
        return self.deviceLogMapper.selectMonitorList(deviceLog)

    def selectDeviceLogList(self, deviceLog: DeviceLog) -> list:  # noqa: N802
        return self.deviceLogMapper.selectDeviceLogList(deviceLog)

    def listHistory(self, deviceLog: DeviceLog) -> list:
        return self.deviceLogMapper.listHistory(deviceLog)

    def countThingsModelInvoke(self, dataCenterParam: DataCenterParam) -> list:  # noqa: N802
        beginTime = None
        endTime = None
        if dataCenterParam.beginTime is not None and dataCenterParam.endTime is not None:
            beginTime = self.parseTime(dataCenterParam.beginTime)
            endTime = self.parseTime(dataCenterParam.endTime)
        return self.deviceLogMapper.countThingsModelInvoke(dataCenterParam, beginTime, endTime)

    def parseTime(self, time: str) -> dt.datetime:  # noqa: N802
        try:
            return _sdf_parse(time, "yyyy-MM-dd HH:mm:ss")  # new SimpleDateFormat(pattern).parse
        except _SdfError as error:
            raise JavaError(
                "时间格式错误: " + java_str(time), "java.lang.IllegalArgumentException"
            ) from error
