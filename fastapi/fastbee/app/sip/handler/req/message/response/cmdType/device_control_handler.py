"""com.fastbee.sip.handler.req.message.response.cmdType.DeviceControlHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/cmdType/DeviceControlHandler.java):
a CmdType whose message is dropped (the handler's body is empty); it registers itself
under "DeviceConfig", the name of the config handler, so a DeviceControl answer has no
handler at all (as in Java)"""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.cmdType.DeviceControlHandler")


class DeviceControlHandler(IMessageHandler):
    def __init__(self, responseMessageHandler) -> None:  # @Autowired ResponseMessageHandler
        self.responseMessageHandler = responseMessageHandler  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.responseMessageHandler.addHandler("DeviceConfig", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        pass
