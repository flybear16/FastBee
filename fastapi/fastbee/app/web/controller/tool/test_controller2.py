"""com.fastbee.web.controller.tool.TestController2 (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/tool/TestController2.java):
an anonymous probe of the device mapper.  It answers nothing: only a duplicate serial number
among the three devices would be heard, as a 500."""

from __future__ import annotations

from fastbee.web import container
from fastbee.web.errors import JavaError


class TestController2:
    def __init__(self) -> None:
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")
        # IDeviceService is injected too, but add() never reads it; it comes with the IoT module.

    def add(self) -> None:
        deviceNumbers = {"D1PGLPG58K88", "D1F0L7P84D8Z", "D1F0L7P84D8Z_2"}
        deviceRelateAlertLogVOList = self.deviceMapper.selectDeviceBySerialNumbers(
            deviceNumbers=deviceNumbers
        )
        bySerialNumber: dict = {}  # Collectors.toMap over a HashMap
        for vo in deviceRelateAlertLogVOList:
            if vo.serialNumber in bySerialNumber:
                raise JavaError(f"Duplicate key {vo.serialNumber}", "java.lang.IllegalStateException")
            bySerialNumber[vo.serialNumber] = vo
