"""com.fastbee.sip.handler.req.message.notify.NotifyMessageHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/notify/NotifyMessageHandler.java):
the handler of a Notify root element: the message goes on to the handler of its CmdType
(Keepalive, Alarm, MobilePosition, MediaStatus)."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.message_handler_abstract import MessageHandlerAbstract

log = logging.getLogger("com.fastbee.sip.handler.req.message.notify.NotifyMessageHandler")


class NotifyMessageHandler(MessageHandlerAbstract):
    def __init__(self, messageRequestProcessor) -> None:
        # @Autowired MessageRequestProcessor; afterPropertiesSet registers this for "Notify"
        super().__init__(messageRequestProcessor, "Notify")
