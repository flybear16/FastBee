"""com.fastbee.sip.handler.req.InviteReqHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/InviteReqHandler.java):
the INVITE a device sends: a 200 and nothing else (no session of it is kept)."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.req_abstract_handler import ReqAbstractHandler
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import InvalidArgumentException, ParseException, SipException

log = logging.getLogger("com.fastbee.sip.handler.req.InviteReqHandler")


class InviteReqHandler(ReqAbstractHandler):
    def __init__(self) -> None:
        super().__init__()
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addRequestProcessor("INVITE", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        log.info("接收到INVITE信息")
        try:
            self.responseAck(evt)
        except (SipException, InvalidArgumentException, ParseException) as e:
            log.error("[回复INVITE信息失败]，%s", e.message)
