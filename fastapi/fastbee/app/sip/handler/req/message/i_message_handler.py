"""com.fastbee.sip.handler.req.message.IMessageHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/IMessageHandler.java):
the handler of one MESSAGE (or of one CmdType under Notify/Response): handlerCmdType(event, device, element)."""

from __future__ import annotations


class IMessageHandler:
    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        raise NotImplementedError
