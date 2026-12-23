"""com.fastbee.data.controller.DeviceUserController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/DeviceUserController.java):
设备用户, the users a device is shared with."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.iot.domain.device_user import DeviceUser
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class DeviceUserController(BaseController):
    def __init__(self) -> None:
        self.deviceUserService = container.bean("com.fastbee.iot.service.IDeviceUserService")

    def list(self, deviceUser: DeviceUser) -> TableDataInfo:  # 查询设备用户列表
        self.startPage()
        return self.getDataTable(self.deviceUserService.selectDeviceUserList(deviceUser))

    def userList(self, user: DeviceUser) -> AjaxResult:  # 获取设备分享用户信息
        return AjaxResult.success(self.deviceUserService.selectShareUser(user))

    def getInfo(self, deviceId: int, userId: int | None = None) -> AjaxResult:  # noqa: N802
        # 获取设备用户详细信息: by device (several rows), or by device and user
        if userId is None:
            return AjaxResult.success(self.deviceUserService.selectDeviceUserByDeviceId(deviceId))
        return AjaxResult.success(
            self.deviceUserService.selectDeviceUserByDeviceIdAndUserId(deviceId, userId)
        )

    def add(self, deviceUser: DeviceUser) -> AjaxResult:  # 新增设备用户
        return self.toAjax(self.deviceUserService.insertDeviceUser(deviceUser))

    def addDeviceUsers(self, deviceUsers: list) -> AjaxResult:  # 新增多个设备用户
        return self.toAjax(self.deviceUserService.insertDeviceUserList(deviceUsers))

    def edit(self, deviceUser: DeviceUser) -> AjaxResult:  # 修改设备用户
        return self.toAjax(self.deviceUserService.updateDeviceUser(deviceUser))

    def remove(self, deviceUser: DeviceUser) -> AjaxResult:  # 删除设备用户
        count = self.deviceUserService.deleteDeviceUser(deviceUser)
        if count == 0:
            return AjaxResult.error(message("device.user.delete.failed.user.not.valid"))
        return AjaxResult.success()
