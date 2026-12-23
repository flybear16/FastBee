"""com.fastbee.data.acl.IotDataAccessGuard (springboot/fastbee-open-api/src/main/java/com/fastbee/data/acl/IotDataAccessGuard.java):
the check a controller makes before it answers for one product or device by its id.  The list
endpoints scope their query by the user's tenancy in the service layer; an endpoint that takes an
id would otherwise let a user read or change another tenant's row."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import security_utils
from fastbee.app.iot.security.iot_credential_access import IotCredentialAccess
from fastbee.web import container
from fastbee.web.errors import ServiceException

DATA_SCOPE_ALL = (
    "1"  # RuoYi 数据范围 1=全部数据权限，种子中 admin/manager/visitor 持有，保持其原有全局可见行为
)


class IotDataAccessGuard:
    def __init__(self) -> None:
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")
        self.deviceUserMapper = container.bean("com.fastbee.iot.mapper.DeviceUserMapper")
        self.productMapper = container.bean("com.fastbee.iot.mapper.ProductMapper")

    def assertDeviceAccessible(self, deviceId: int | None) -> None:
        self._checkDevice(self.deviceMapper.selectDeviceByDeviceId(deviceId))

    def assertDeviceAccessibleBySerialNumber(self, serialNumber: str | None) -> None:
        self._checkDevice(self.deviceMapper.selectDeviceBySerialNumber(serialNumber))

    def assertProductAccessible(self, product: Any) -> None:
        """With a product id, or with the product itself (overloaded in Java)."""
        if not hasattr(product, "productId"):
            product = self.productMapper.selectProductByProductId(product)
        if product is not None and not IotCredentialAccess.canManageProduct(self._currentUser(), product):
            raise ServiceException("无权访问其他租户的产品")

    def _checkDevice(self, device: Any) -> None:
        if device is None:
            return
        user = self._currentUser()
        if (
            self._isGlobal(user)
            or device.userId == user.userId
            or device.tenantId == user.userId
            or self._isShared(device.deviceId, user.userId)
        ):
            return
        raise ServiceException("无权访问其他用户的设备")

    def _isShared(self, deviceId: int | None, userId: int | None) -> bool:
        share = self.deviceUserMapper.selectDeviceUserByDeviceIdAndUserId(deviceId, userId)
        return share is not None and "2" != share.delFlag

    def _isGlobal(self, user: Any) -> bool:
        if security_utils.isAdmin(user.userId):
            return True
        return user.roles is not None and any(DATA_SCOPE_ALL == role.dataScope for role in user.roles)

    def _currentUser(self) -> Any:
        loginUser = security_utils.getLoginUser()
        if loginUser is None or loginUser.user is None:
            raise ServiceException("登录状态已失效，请重新登录")
        return loginUser.user
