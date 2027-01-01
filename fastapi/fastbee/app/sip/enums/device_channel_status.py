"""com.fastbee.sip.enums.DeviceChannelStatus (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/enums/DeviceChannelStatus.java)."""

from __future__ import annotations


class DeviceChannelStatus:
    """The enum with an Integer value: 1-未使用，2-在线，3-离线，4-禁用."""


    def __init__(self, name: str, value: int) -> None:
        self.name = name
        self.value = value

    def getValue(self) -> int:  # noqa: N802
        return self.value

    def __repr__(self) -> str:
        return f"DeviceChannelStatus.{self.name}"

    def __str__(self) -> str:
        return self.name


DeviceChannelStatus.notused = DeviceChannelStatus("notused", 1)
DeviceChannelStatus.online = DeviceChannelStatus("online", 2)
DeviceChannelStatus.offline = DeviceChannelStatus("offline", 3)
DeviceChannelStatus.off = DeviceChannelStatus("off", 4)
