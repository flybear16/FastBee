"""com.fastbee.common.enums.DeviceStatus (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/DeviceStatus.java):
设备状态（1-未激活，2-禁用，3-在线，4-离线）."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

# (type, code, description) of each constant, in declaration order
_MEMBERS = {
    "UNACTIVATED": (1, "NOTACTIVE", "未激活"),
    "FORBIDDEN": (2, "DISABLE", "禁用"),
    "ONLINE": (3, "ONLINE", "在线"),
    "OFFLINE": (4, "OFFLINE", "离线"),
}


class DeviceStatus(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.DeviceStatus"
    __constants__ = tuple(_MEMBERS)

    @property
    def type(self) -> int:  # noqa: A003
        return _MEMBERS[str(self)][0]

    @property
    def code(self) -> str:
        return _MEMBERS[str(self)][1]

    @property
    def description(self) -> str:
        return _MEMBERS[str(self)][2]


DeviceStatus.__constants__ = tuple(_MEMBERS)
for _name, _value in _MEMBERS.items():
    setattr(DeviceStatus, _name, DeviceStatus(_name))


def convert_type(type_: int) -> "DeviceStatus | None":  # noqa: N802, A002
    for name in _MEMBERS:
        if _MEMBERS[name][0] == type_:
            return DeviceStatus(name)
    return None


def convert_code(code: str) -> "DeviceStatus | None":  # noqa: N802, A002
    for name in _MEMBERS:
        if _MEMBERS[name][1] == code:
            return DeviceStatus(name)
    return None
