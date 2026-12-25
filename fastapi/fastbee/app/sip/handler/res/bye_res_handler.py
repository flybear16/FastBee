"""com.fastbee.sip.handler.res.ByeResHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/res/ByeResHandler.java):
the 2xx of a BYE: nothing is done."""

from __future__ import annotations

from fastbee.app.sip.handler.i_res_handler import IResHandler
from fastbee.app.sip.server import sip_layer


class ByeResHandler(IResHandler):
    def __init__(self) -> None:
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addResponseProcessor("BYE", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        pass
