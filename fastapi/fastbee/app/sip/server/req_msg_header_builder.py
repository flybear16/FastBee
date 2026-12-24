"""com.fastbee.sip.server.ReqMsgHeaderBuilder (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/ReqMsgHeaderBuilder.java)."""

from __future__ import annotations

from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import SipFactory
from fastbee.app.sip.util.sip_util import SipUtil
from fastbee.web import container


class ReqMsgHeaderBuilder:
    def __init__(self) -> None:
        self.sipFactory = SipFactory.getInstance()  # @Autowired SipFactory  # noqa: N806
        self.sipserver = sip_layer.udpSipServer()  # @Qualifier("udpSipServer") SipProvider
        self.sipCacheService = container.bean("com.fastbee.sip.service.ISipCacheService")  # noqa: N806

    def createInviteRequest(  # noqa: N802
        self,
        device,
        sipConfig,
        channelId: str,
        content: str,
        ssrc: str,
        fromTag: str,  # noqa: N803
    ):
        headerFactory = self.sipFactory.createHeaderFactory()  # noqa: N806
        addressFactory = self.sipFactory.createAddressFactory()  # noqa: N806
        # 请求行
        requestLine = addressFactory.createSipURI(channelId, device.hostAddress)  # noqa: N806
        # via
        viaHeaders = []  # noqa: N806
        viaHeader = headerFactory.createViaHeader(  # noqa: N806
            device.ip, device.port, device.transport, SipUtil.getNewViaTag()
        )
        viaHeader.setRPort()
        viaHeaders.append(viaHeader)
        # from
        fromSipURI = addressFactory.createSipURI(  # noqa: N806
            sipConfig.serverSipid, sipConfig.domain
        )
        fromAddress = addressFactory.createAddress(fromSipURI)  # noqa: N806
        # 必须要有标记，否则无法创建会话，无法回应ack
        fromHeader = headerFactory.createFromHeader(fromAddress, fromTag)  # noqa: N806
        # to
        toSipURI = addressFactory.createSipURI(channelId, sipConfig.domain)  # noqa: N806
        toAddress = addressFactory.createAddress(toSipURI)  # noqa: N806
        toHeader = headerFactory.createToHeader(toAddress, None)  # noqa: N806

        # callid
        callIdHeader = self.sipserver.getNewCallId()  # noqa: N806

        # Forwards
        maxForwards = headerFactory.createMaxForwardsHeader(70)  # noqa: N806

        # ceq
        cSeqHeader = headerFactory.createCSeqHeader(  # noqa: N806
            self.sipCacheService.getCSEQ(sipConfig.serverSipid), "INVITE"
        )
        request = self.sipFactory.createMessageFactory().createRequest(
            requestLine, "INVITE", callIdHeader, cSeqHeader, fromHeader, toHeader, viaHeaders, maxForwards
        )

        concatAddress = addressFactory.createAddress(
            addressFactory.createSipURI(sipConfig.serverSipid, sipConfig.ip + ":" + str(sipConfig.port))
        )

        request.addHeader(headerFactory.createContactHeader(concatAddress))
        # Subject
        subjectHeader = headerFactory.createSubjectHeader(  # noqa: N806
            "%s:%s,%s:%s" % (channelId, ssrc, sipConfig.ip, 0)
        )
        request.addHeader(subjectHeader)
        contentTypeHeader = headerFactory.createContentTypeHeader("APPLICATION", "SDP")  # noqa: N806
        request.setContent(content, contentTypeHeader)
        return request

    def createByeRequest(self, device, sipConfig, channelId: str, invite):  # noqa: N802
        factory = SipFactory.getInstance()
        headerFactory = factory.createHeaderFactory()  # noqa: N806
        addressFactory = factory.createAddressFactory()  # noqa: N806
        # 请求行
        requestLine = addressFactory.createSipURI(channelId, device.hostAddress)  # noqa: N806
        # via
        viaHeaders = []  # noqa: N806
        viaHeader = headerFactory.createViaHeader(  # noqa: N806
            device.ip, device.port, device.transport, SipUtil.getNewViaTag()
        )
        viaHeader.setRPort()
        viaHeaders.append(viaHeader)
        # from
        fromSipURI = addressFactory.createSipURI(sipConfig.serverSipid, sipConfig.domain)  # noqa: N806
        fromAddress = addressFactory.createAddress(fromSipURI)  # noqa: N806
        fromHeader = headerFactory.createFromHeader(fromAddress, invite.fromTag)  # noqa: N806
        # to
        toSipURI = addressFactory.createSipURI(channelId, device.hostAddress)  # noqa: N806
        toAddress = addressFactory.createAddress(toSipURI)  # noqa: N806
        toHeader = headerFactory.createToHeader(toAddress, SipUtil.getNewTag())  # noqa: N806
        # Forwards
        maxForwards = headerFactory.createMaxForwardsHeader(70)  # noqa: N806
        # ceq
        cSeqHeader = headerFactory.createCSeqHeader(  # noqa: N806
            self.sipCacheService.getCSEQ(sipConfig.serverSipid), "BYE"
        )
        callIdHeader = headerFactory.createCallIdHeader(invite.callId)  # noqa: N806
        request = factory.createMessageFactory().createRequest(
            requestLine, "BYE", callIdHeader, cSeqHeader, fromHeader, toHeader, viaHeaders, maxForwards
        )

        concatAddress = addressFactory.createAddress(
            addressFactory.createSipURI(sipConfig.serverSipid, sipConfig.ip + ":" + str(sipConfig.port))
        )
        request.addHeader(headerFactory.createContactHeader(concatAddress))
        return request
