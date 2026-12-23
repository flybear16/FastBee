"""com.fastbee.iot.service.impl.DeviceUserServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/DeviceUserServiceImpl.java):
设备用户, the users a device is shared with."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.iot.domain.device_user import DeviceUser
from fastbee.app.iot.model.user_id_device_id_model import UserIdDeviceIdModel
from fastbee.web import container
from fastbee.web.errors import JavaError

DUPLICATE_KEY = "org.springframework.dao.DuplicateKeyException"


class DeviceUserServiceImpl:
    def __init__(self) -> None:
        self.deviceUserMapper = container.bean("com.fastbee.iot.mapper.DeviceUserMapper")

    def selectDeviceUserByDeviceId(self, deviceId: int | None) -> list:  # noqa: N802
        return self.deviceUserMapper.selectDeviceUserByDeviceId(deviceId)

    def selectDeviceUserList(self, deviceUser: DeviceUser) -> list:  # noqa: N802
        return self.deviceUserMapper.selectDeviceUserList(deviceUser)

    def selectShareUser(self, deviceUser: DeviceUser) -> Any:  # noqa: N802
        return self.deviceUserMapper.selectShareUser(deviceUser)

    def insertDeviceUser(self, deviceUser: DeviceUser) -> int:  # noqa: N802
        deviceUsers = self.selectDeviceUserList(deviceUser)
        if deviceUsers:
            raise JavaError("该用户已添加, 禁止重复添加")
        deviceUser.createTime = date_utils.getNowDate()
        deviceUser.isOwner = 0
        sysUser = security_utils.getLoginUser().user
        deviceUser.tenantId = sysUser.userId
        deviceUser.tenantName = sysUser.userName
        return self.deviceUserMapper.insertDeviceUser(deviceUser)

    def updateDeviceUser(self, deviceUser: DeviceUser) -> int:  # noqa: N802
        deviceUser.updateTime = date_utils.getNowDate()
        return self.deviceUserMapper.updateDeviceUser(deviceUser)

    def deleteDeviceUserByDeviceIds(self, deviceIds: list) -> int:  # noqa: N802
        return self.deviceUserMapper.deleteDeviceUserByDeviceIds(deviceIds)

    def deleteDeviceUserByDeviceId(self, deviceId: int | None) -> int:  # noqa: N802
        return self.deviceUserMapper.deleteDeviceUserByDeviceId(
            UserIdDeviceIdModel(userId=None, deviceId=deviceId)
        )

    def insertDeviceUserList(self, deviceUsers: list) -> int:  # noqa: N802
        try:
            for deviceUser in deviceUsers:
                deviceUser.createTime = date_utils.getNowDate()
                deviceUser.isOwner = 0
                sysUser = security_utils.getLoginUser().user
                deviceUser.tenantId = sysUser.userId
                deviceUser.tenantName = sysUser.userName
            return self.deviceUserMapper.insertDeviceUserList(deviceUsers)
        except JavaError as error:
            if error.java_class != DUPLICATE_KEY:
                raise
            raise JavaError("存在设备已经与用户绑定") from None

    def selectDeviceUserByDeviceIdAndUserId(self, deviceId: int | None, userId: int | None) -> Any:  # noqa: N802
        return self.deviceUserMapper.selectDeviceUserByDeviceIdAndUserId(deviceId, userId)

    def deleteDeviceUser(self, deviceUser: DeviceUser) -> int:
        return self.deviceUserMapper.deleteDeviceUser(deviceUser)
