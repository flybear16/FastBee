"""com.fastbee.data.controller.FirmwareController — Python-only controller(fastbee-app 的
固件接口需要,Java 上游无此域;清单条目 module=fastbee-port/python-only)。"""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.iot.domain.firmware import Firmware
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class FirmwareController(BaseController):
    def __init__(self) -> None:
        self.firmwareService = container.bean("com.fastbee.iot.service.IFirmwareService")
        self.accessGuard = container.bean("com.fastbee.data.acl.IotDataAccessGuard")

    def list(self, firmware: Firmware) -> TableDataInfo:  # 查询固件列表
        self.startPage()
        return self.getDataTable(self.firmwareService.selectFirmwareList(firmware))

    def getInfo(self, firmwareId: int) -> AjaxResult:  # noqa: N802  # 获取固件详细信息
        return AjaxResult.success(self.firmwareService.selectFirmwareByFirmwareId(firmwareId))

    def getLatest(self, deviceId: int) -> AjaxResult:  # noqa: N802  # 获取设备产品的最新固件
        self.accessGuard.assertDeviceAccessible(deviceId)
        return AjaxResult.success(self.firmwareService.selectLatestFirmwareByDeviceId(deviceId))

    def add(self, firmware: Firmware) -> AjaxResult:  # 新增固件
        return self.toAjax(self.firmwareService.insertFirmware(firmware))

    def edit(self, firmware: Firmware) -> AjaxResult:  # 修改固件
        return self.toAjax(self.firmwareService.updateFirmware(firmware))

    def remove(self, firmwareIds: list) -> AjaxResult:  # 删除固件
        return self.toAjax(self.firmwareService.deleteFirmwareByFirmwareIds(firmwareIds))
