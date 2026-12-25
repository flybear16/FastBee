"""com.fastbee.sip.handler.req.CancelReqHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/CancelReqHandler.java):
the CANCEL a device sends: a 200."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.req_abstract_handler import ReqAbstractHandler
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import InvalidArgumentException, ParseException, SipException

log = logging.getLogger("com.fastbee.sip.handler.req.CancelReqHandler")


class CancelReqHandler(ReqAbstractHandler):
    def __init__(self) -> None:
        super().__init__()
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addRequestProcessor("CANCEL", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        log.info("接收到CANCEL信息")
        try:
            self.responseAck(evt)
        except (SipException, InvalidArgumentException, ParseException) as e:
            log.error("[回复CANCEL信息失败]，%s", e.message)
