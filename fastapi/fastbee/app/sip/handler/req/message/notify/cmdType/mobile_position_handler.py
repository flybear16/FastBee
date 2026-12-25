"""com.fastbee.sip.handler.req.message.notify.cmdType.MobilePositionHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/notify/cmdType/MobilePositionHandler.java):
a MobilePosition notify: dropped (the handler's body is empty)."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler

log = logging.getLogger("com.fastbee.sip.handler.req.message.notify.cmdType.MobilePositionHandler")


class MobilePositionHandler(IMessageHandler):
    def __init__(self, notifyMessageHandler) -> None:  # @Autowired NotifyMessageHandler
        self.notifyMessageHandler = notifyMessageHandler  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.notifyMessageHandler.addHandler("MobilePosition", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        pass
