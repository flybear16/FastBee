"""com.fastbee.sip.handler.req.UnknowReqHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/UnknowReqHandler.java):
the methods the backend has no handler for — a warning, no answer."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.req_abstract_handler import ReqAbstractHandler

log = logging.getLogger("com.fastbee.sip.handler.req.UnknowReqHandler")


class UnknowReqHandler(ReqAbstractHandler):
    def processMsg(self, evt) -> None:  # noqa: N802
        log.warning("Unknow the method! Method:%s", evt.getRequest().getMethod())
