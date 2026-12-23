"""com.fastbee.iot.service.impl.DeviceLogServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/DeviceLogServiceImpl.java):
设备日志, forwarded to the ILogService; a query without a monitor flag reads the ordinary logs."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.iot.domain.device_log import DeviceLog
from fastbee.app.iot.tsdb.service.impl.my_sql_log_service_impl import MySqlLogServiceImpl
from fastbee.web import container


class DeviceLogServiceImpl:
    def __init__(self) -> None:
        # ILogService: the only implementation the application builds
        self.logService: MySqlLogServiceImpl = container.bean(
            "com.fastbee.iot.tsdb.service.impl.MySqlLogServiceImpl"
        )

    def selectMonitorList(self, deviceLog: DeviceLog) -> list:  # noqa: N802
        return self.logService.selectMonitorList(deviceLog)

    def selectDeviceLogList(self, deviceLog: DeviceLog) -> list:  # noqa: N802
        if deviceLog.isMonitor is None:
            deviceLog.isMonitor = 0
        return self.logService.selectDeviceLogList(deviceLog)

    def insertDeviceLog(self, deviceLog: DeviceLog) -> int:  # noqa: N802
        deviceLog.createTime = date_utils.getNowDate()
        loginUser = security_utils.getLoginUser()
        deviceLog.tenantId = loginUser.deptUserId
        deviceLog.userId = loginUser.userId
        deviceLog.createBy = loginUser.username
        return self.logService.saveDeviceLog(deviceLog)

    def listHistory(self, deviceLog: DeviceLog) -> list:
        return self.logService.listHistory(deviceLog)

    def countThingsModelInvoke(self, dataCenterParam: Any) -> list:  # noqa: N802
        return self.logService.countThingsModelInvoke(dataCenterParam)
