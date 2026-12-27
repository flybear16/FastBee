"""com.fastbee.iot.service.impl.FirmwareServiceImpl — Python-only service(fastbee-app 的
固件接口需要,Java 上游无此域)。getLatest 按设备找产品,再取产品的最新固件。"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.firmware import Firmware
from fastbee.web import container
from fastbee.web.errors import NullPointerException


def _npe(value: Any) -> None:
    """A getter the Java code unboxes or dereferences without a null check."""
    if value is None:
        raise NullPointerException(None)


class FirmwareServiceImpl:
    def __init__(self) -> None:
        self.firmwareMapper = container.bean("com.fastbee.iot.mapper.FirmwareMapper")
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")

    def selectFirmwareByFirmwareId(self, firmwareId: int | None) -> Any:  # noqa: N802
        return self.firmwareMapper.selectFirmwareByFirmwareId(firmwareId)

    def selectFirmwareList(self, firmware: Firmware) -> list:  # noqa: N802
        return self.firmwareMapper.selectFirmwareList(firmware)

    def selectLatestFirmwareByDeviceId(self, deviceId: int | None) -> Any:  # noqa: N802
        device = self.deviceMapper.selectDeviceByDeviceId(deviceId)
        _npe(device)  # getProductId()
        return self.firmwareMapper.selectLatestFirmwareByProductId(device.productId)

    def insertFirmware(self, firmware: Firmware) -> int:  # noqa: N802
        firmware.createTime = date_utils.getNowDate()
        return self.firmwareMapper.insertFirmware(firmware)

    def updateFirmware(self, firmware: Firmware) -> int:  # noqa: N802
        firmware.updateTime = date_utils.getNowDate()
        return self.firmwareMapper.updateFirmware(firmware)

    def deleteFirmwareByFirmwareIds(self, firmwareIds: list) -> int:  # noqa: N802
        return self.firmwareMapper.deleteFirmwareByFirmwareIds(firmwareIds)
