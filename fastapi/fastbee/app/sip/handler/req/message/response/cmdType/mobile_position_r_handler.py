"""com.fastbee.sip.handler.req.message.response.cmdType.MobilePositionRHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/cmdType/MobilePositionRHandler.java):
the MobilePosition answer: dropped (the handler's body is empty)."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.cmdType.MobilePositionRHandler")


class MobilePositionRHandler(IMessageHandler):
    def __init__(self, responseMessageHandler) -> None:  # @Autowired ResponseMessageHandler
        self.responseMessageHandler = responseMessageHandler  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.responseMessageHandler.addHandler("MobilePosition", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        pass
