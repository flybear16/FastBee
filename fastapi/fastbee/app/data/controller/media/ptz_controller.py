"""com.fastbee.data.controller.media.PtzController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/PtzController.java):
云台控制."""

from __future__ import annotations

import logging

from fastbee.app.sip.enums.direct import Direct
from fastbee.app.sip.model.ptz_direction_input import PtzDirectionInput
from fastbee.app.sip.model.ptzscale_input import PtzscaleInput
from fastbee.web import container
from fastbee.web.jackson import AjaxResult

log = logging.getLogger("fastbee.PtzController")


class PtzController:
    def __init__(self) -> None:
        self.ptzCmdService = container.bean("com.fastbee.sip.service.IPtzCmdService")  # @Autowired  # noqa: N806

    def direction(  # 云台方向控制
        self, deviceId: str, channelId: str, ptzDirectionInput: PtzDirectionInput
    ) -> AjaxResult:
        direct = None
        leftRight = ptzDirectionInput.leftRight
        upDown = ptzDirectionInput.upDown
        if leftRight == 1:
            direct = Direct.RIGHT
        elif leftRight == 2:
            direct = Direct.LEFT
        elif upDown == 1:
            direct = Direct.UP
        elif upDown == 2:
            direct = Direct.DOWN
        else:
            direct = Direct.STOP
        speed = ptzDirectionInput.moveSpeed
        return AjaxResult.success(
            "success!", self.ptzCmdService.directPtzCmd(deviceId, channelId, direct, speed)
        )

    def scale(  # 云台缩放控制
        self, deviceId: str, channelId: str, ptzscaleInput: PtzscaleInput
    ) -> AjaxResult:
        direct = None
        if ptzscaleInput.inOut == 1:
            direct = Direct.ZOOM_IN
        elif ptzscaleInput.inOut == 2:
            direct = Direct.ZOOM_OUT
        else:
            direct = Direct.STOP
        speed = ptzscaleInput.scaleSpeed
        return AjaxResult.success(
            "success!", self.ptzCmdService.directPtzCmd(deviceId, channelId, direct, speed)
        )

    def ptzControl(  # 云台ptz控制  # noqa: N802
        self, deviceId: str, channelId: str, direct: Direct, speed: int
    ) -> AjaxResult:
        return AjaxResult.success(
            "success!", self.ptzCmdService.directPtzCmd(deviceId, channelId, direct, speed)
        )

    def ptzControlStop(self, deviceId: str, channelId: str) -> AjaxResult:  # noqa: N802  # 云台停止控制
        return AjaxResult.success(
            "success!", self.ptzCmdService.directPtzCmd(deviceId, channelId, Direct.STOP, 0)
        )
