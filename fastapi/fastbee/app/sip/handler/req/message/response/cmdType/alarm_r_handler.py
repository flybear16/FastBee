"""com.fastbee.sip.handler.req.message.response.cmdType.AlarmRHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/cmdType/AlarmRHandler.java):
the Alarm answer: dropped (the handler's body is empty); it registers itself under "Alarm"."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.cmdType.AlarmRHandler")


class AlarmRHandler(IMessageHandler):
    def __init__(self, responseMessageHandler) -> None:  # @Autowired ResponseMessageHandler
        self.responseMessageHandler = responseMessageHandler  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.responseMessageHandler.addHandler("Alarm", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        pass
