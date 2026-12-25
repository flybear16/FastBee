"""com.fastbee.sip.handler.res.InviteResHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/res/InviteResHandler.java):
the 2xx of an INVITE: the ACK of the dialog, its request URI taken from the Via of the response (the Via of an INVITE names the device in this backend), sent on the dialog."""

from __future__ import annotations

from fastbee.app.sip.handler.i_res_handler import IResHandler
from fastbee.app.sip.handler.req.req_abstract_handler import print_stack_trace
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import InvalidArgumentException, ParseException, SipException


class InviteResHandler(IResHandler):
    def __init__(self) -> None:
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addResponseProcessor("INVITE", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        response = evt.getResponse()
        dialog = evt.getDialog()
        cseq = response.getHeader("CSeq")
        try:
            reqAck = dialog.createAck(cseq.getSeqNumber())  # noqa: N815
            requestURI = reqAck.getRequestURI()  # noqa: N815
            viaHeader = response.getHeader("Via")  # noqa: N815
            requestURI.setHost(viaHeader.getHost())
            requestURI.setPort(viaHeader.getPort())
            reqAck.setRequestURI(requestURI)
            dialog.sendAck(reqAck)
        except (InvalidArgumentException, SipException, ParseException) as e:
            print_stack_trace(e)  # e.printStackTrace()
