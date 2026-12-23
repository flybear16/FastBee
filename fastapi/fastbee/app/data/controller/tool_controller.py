"""com.fastbee.data.controller.ToolController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ToolController.java):
the device-facing helpers under /iot/tool.  Only the clock is ported so far."""

from __future__ import annotations

import time


class ToolController:
    def ntp(self, deviceSendTime: int) -> dict:
        """获取NTP时间: the device's own send time and the server's clock twice."""
        ntpJson: dict = {}
        ntpJson["deviceSendTime"] = deviceSendTime
        ntpJson["serverRecvTime"] = time.time_ns() // 1_000_000
        ntpJson["serverSendTime"] = time.time_ns() // 1_000_000
        return ntpJson
