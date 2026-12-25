"""com.fastbee.sip.handler.IResHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/IResHandler.java):
the response handler interface — processMsg(ResponseEvent), by the CSeq method it is registered for."""

from __future__ import annotations


class IResHandler:
    def processMsg(self, evt) -> None:  # noqa: N802
        raise NotImplementedError
