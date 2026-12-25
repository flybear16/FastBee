"""com.fastbee.sip.handler.req.message.response.cmdType.DeviceConfigHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/cmdType/DeviceConfigHandler.java):
a DeviceConfig answer: dropped (the handler's body is empty); DeviceControlHandler
registers under the same name."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.cmdType.DeviceConfigHandler")


class DeviceConfigHandler(IMessageHandler):
    def __init__(self, responseMessageHandler) -> None:  # @Autowired ResponseMessageHandler
        self.responseMessageHandler = responseMessageHandler  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.responseMessageHandler.addHandler("DeviceConfig", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        pass
