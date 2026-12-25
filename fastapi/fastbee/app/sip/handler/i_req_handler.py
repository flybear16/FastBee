"""com.fastbee.sip.handler.IReqHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/IReqHandler.java):
the request handler interface — processMsg(RequestEvent) — every handler under handler/req
implements beside ReqAbstractHandler."""

from __future__ import annotations


class IReqHandler:
    def processMsg(self, evt) -> None:  # noqa: N802
        raise NotImplementedError
