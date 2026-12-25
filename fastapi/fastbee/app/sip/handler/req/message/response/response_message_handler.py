"""com.fastbee.sip.handler.req.message.response.ResponseMessageHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/ResponseMessageHandler.java):
the handler of a Response root element: the message goes on to the handler of its CmdType
(Alarm, Catalog, ConfigDownload, DeviceConfig, DeviceInfo, DeviceStatus, MobilePosition)."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.message_handler_abstract import MessageHandlerAbstract

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.ResponseMessageHandler")


class ResponseMessageHandler(MessageHandlerAbstract):
    def __init__(self, messageRequestProcessor) -> None:
        # @Autowired MessageRequestProcessor; afterPropertiesSet registers this for "Response"
        super().__init__(messageRequestProcessor, "Response")
