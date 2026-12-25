"""com.fastbee.sip.handler.req.message.MessageHandlerAbstract (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/MessageHandlerAbstract.java):
the handler of a root element (Notify, Response): the message goes to the handler registered
for its CmdType; a CmdType nobody registered for is dropped without an answer."""

from __future__ import annotations

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler
from fastbee.app.sip.util.xml_util import getText


class MessageHandlerAbstract(IMessageHandler):
    def __init__(self, messageRequestProcessor, messageType: str) -> None:
        self.messageHandlerMap: dict[str, IMessageHandler] = {}
        # @Autowired MessageRequestProcessor; afterPropertiesSet registers this for the root element
        messageRequestProcessor.addHandler(messageType, self)

    def addHandler(self, cmdType: str, messageHandler: IMessageHandler) -> None:  # noqa: N803
        self.messageHandlerMap[cmdType] = messageHandler

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        cmd = getText(element, "CmdType")
        messageHandler = self.messageHandlerMap.get(cmd)
        if messageHandler is not None:
            messageHandler.handlerCmdType(evt, device, element)


__all__ = ["MessageHandlerAbstract"]
