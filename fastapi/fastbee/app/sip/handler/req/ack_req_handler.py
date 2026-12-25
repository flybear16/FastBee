"""com.fastbee.sip.handler.req.AckReqHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/AckReqHandler.java):
an ACK a device sends: answered 200 (as Java does, though ACK takes no answer)."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.req_abstract_handler import ReqAbstractHandler
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import InvalidArgumentException, ParseException, SipException

log = logging.getLogger("com.fastbee.sip.handler.req.AckReqHandler")


class AckReqHandler(ReqAbstractHandler):
    def __init__(self) -> None:
        super().__init__()
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addRequestProcessor("ACK", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        log.info("接收到ACK信息")
        try:
            self.responseAck(evt)
        except (SipException, InvalidArgumentException, ParseException) as e:
            log.error("[回复ACK信息失败]，%s", e.message)
