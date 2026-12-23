"""com.fastbee.data.controller.DeviceLogController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/DeviceLogController.java):
设备日志: the monitor series of a device, the paged log list, and a log written by hand."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.iot.domain.device_log import DeviceLog
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class DeviceLogController(BaseController):
    def __init__(self) -> None:
        self.deviceLogService = container.bean("com.fastbee.iot.service.IDeviceLogService")

    def monitorList(self, deviceLog: DeviceLog) -> TableDataInfo:  # noqa: N802  # 查询设备的监测数据
        return self.getDataTable(self.deviceLogService.selectMonitorList(deviceLog))

    def list(self, deviceLog: DeviceLog) -> TableDataInfo:  # 查询设备日志列表
        self.startPage()
        return self.getDataTable(self.deviceLogService.selectDeviceLogList(deviceLog))

    def add(self, deviceLog: DeviceLog) -> AjaxResult:  # 新增设备日志
        return self.toAjax(self.deviceLogService.insertDeviceLog(deviceLog))
