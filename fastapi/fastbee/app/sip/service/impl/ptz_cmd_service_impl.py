"""com.fastbee.sip.service.impl.PtzCmdServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/PtzCmdServiceImpl.java)."""


from __future__ import annotations

import logging

from fastbee.app.sip.server.msg.device_control import DeviceControl
from fastbee.web import container
from fastbee.web.jackson import HashMap

log = logging.getLogger("com.fastbee.sip.service.impl.PtzCmdServiceImpl")


class PtzCmdServiceImpl:
    def __init__(self) -> None:
        self.messageInvoker = container.bean("com.fastbee.sip.server.MessageInvoker")  # noqa: N806
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N806

    def directPtzCmd(  # noqa: N802
        self, deviceId: str, channelId: str, direct, speed: int | None
    ) -> bool:
        directAndSpeed: HashMap = HashMap()
        directAndSpeed[direct] = speed
        dev = self.sipDeviceService.selectSipDeviceBySipId(deviceId)
        if dev is not None:
            control = DeviceControl()
            control.setPtzDirect(directAndSpeed)
            control.deviceId = channelId
            self.messageInvoker.deviceControl(dev, control)
            return True
        return False
