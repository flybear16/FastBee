"""com.fastbee.iot.security.IotCredentialAccess (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/security/IotCredentialAccess.java):
which products and devices a user may manage or use."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import security_utils
from fastbee.web.errors import NullPointerException


class IotCredentialAccess:
    @staticmethod
    def isPlatformManager(user: Any) -> bool:
        """The admin, or a user holding an enabled manager role with the whole data scope."""
        return security_utils.isAdmin(user.userId) or (
            user.roles is not None
            and any(
                "manager" == role.roleKey and "1" == role.dataScope and "0" == role.status
                for role in user.roles
            )
        )

    @staticmethod
    def managedTenantId(user: Any) -> int | None:
        """A null scope is reserved for platform managers."""
        return None if IotCredentialAccess.isPlatformManager(user) else _require(user.userId)

    @staticmethod
    def canManageProduct(user: Any, product: Any) -> bool:
        return IotCredentialAccess.isPlatformManager(user) or _require(user.userId) == product.tenantId

    @staticmethod
    def canUseProduct(user: Any, product: Any) -> bool:
        return "2" != product.delFlag and (
            IotCredentialAccess.canManageProduct(user, product)
            or (1 == product.isSys and 2 == product.status)
        )

    @staticmethod
    def canManageDevice(user: Any, device: Any) -> bool:
        return (
            IotCredentialAccess.isPlatformManager(user)
            or _require(user.userId) == device.userId
            or user.userId == device.tenantId
        )


def _require(value):
    """Objects.requireNonNull."""
    if value is None:
        raise NullPointerException(None)
    return value
