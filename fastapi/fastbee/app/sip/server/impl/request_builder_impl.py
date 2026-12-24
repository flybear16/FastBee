"""com.fastbee.sip.server.impl.RequestBuilderImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/impl/RequestBuilderImpl.java)."""

from __future__ import annotations

from typing import Any

from fastbee.app.sip.server.jain_sip import (
    AuthorizationHeader,
    ContentTypeHeader,
    Request,
    SipFactory,
    SipURI,
)


class RequestBuilderImpl:
    def __init__(self, sipFactory: SipFactory) -> None:  # noqa: N803
        self.sipFactory = sipFactory  # noqa: N806
        self.host: str | None = None
        self.port: int = 0
        self.user: str | None = None
        self.method: str | None = None
        self.transportTcp: bool = False  # noqa: N806
        self.cSeq: int = 1  # long cSeq = 1L  # noqa: N806
        self.viaHeaders: list = []  # noqa: N806

        self.contactHeader = None  # noqa: N806
        self.subjectHeader = None  # noqa: N806
        self.fromHeader = None  # noqa: N806
        self.toHeader = None  # noqa: N806
        self.authorizationHeader: AuthorizationHeader | None = None  # noqa: N806
        self.contentTypeHeader: ContentTypeHeader | None = None  # noqa: N806
        self.content: bytes | None = None
        self.requestLine: SipURI | None = None  # noqa: N806

    def requestLine_(self, sipId: str, host: str, port: int) -> "RequestBuilderImpl":  # noqa: N802  # Java requestLine(...)
        self.requestLine = self.sipFactory.createAddressFactory().createSipURI(sipId, host + ":" + str(port))
        return self

    def user_(self, user: str) -> "RequestBuilderImpl":  # Java user(...)
        self.user = user
        return self

    def method_(self, method: str) -> "RequestBuilderImpl":  # Java method(...)
        self.method = method
        return self

    def via(self, host: str, port: int, transport: str, viaTag: str | None) -> "RequestBuilderImpl":  # noqa: N802
        self.port = port
        self.transportTcp = transport == "TCP"
        self.host = host
        viaHeader = self.sipFactory.createHeaderFactory().createViaHeader(host, port, transport, viaTag)
        viaHeader.setRPort()
        self.viaHeaders.append(viaHeader)
        return self

    def from_(self, sipId: str, domain: str, fromTag: str | None) -> "RequestBuilderImpl":  # noqa: N802  # Java's from(...)
        fromURI = self.sipFactory.createAddressFactory().createSipURI(sipId, domain)  # noqa: N806
        fromAddress = self.sipFactory.createAddressFactory().createAddress(fromURI)  # noqa: N806
        self.fromHeader = self.sipFactory.createHeaderFactory().createFromHeader(fromAddress, fromTag)
        return self

    def to(self, sipId: str, domain: str, toTag: str | None) -> "RequestBuilderImpl":  # noqa: N802
        fromURI = self.sipFactory.createAddressFactory().createSipURI(sipId, domain)  # noqa: N806
        fromAddress = self.sipFactory.createAddressFactory().createAddress(fromURI)  # noqa: N806
        self.toHeader = self.sipFactory.createHeaderFactory().createToHeader(fromAddress, toTag)

        return self

    def contact(self, user: str, port: int) -> "RequestBuilderImpl":  # noqa: N802
        concatAddress = self.sipFactory.createAddressFactory().createAddress(
            self.sipFactory.createAddressFactory().createSipURI(user, user + ":" + str(port))
        )
        self.contactHeader = self.sipFactory.createHeaderFactory().createContactHeader(concatAddress)
        return self

    def cSeq_(self, cSeq: int) -> "RequestBuilderImpl":  # noqa: N802  # Java cSeq(...)
        self.cSeq = cSeq
        return self

    def subject(self, subject: str) -> "RequestBuilderImpl":
        self.subjectHeader = self.sipFactory.createHeaderFactory().createSubjectHeader(subject)

        return self

    def contentxml(self, content: bytes) -> "RequestBuilderImpl":  # noqa: N802
        self.contentTypeHeader = self.sipFactory.createHeaderFactory().createContentTypeHeader(
            "APPLICATION", "MANSCDP+xml"
        )
        self.content = content
        return self

    def contentsdp(self, content: bytes) -> "RequestBuilderImpl":  # noqa: N802
        self.contentTypeHeader = self.sipFactory.createHeaderFactory().createContentTypeHeader(
            "APPLICATION", "SDP"
        )
        self.content = content
        return self

    def authorization(self, header: AuthorizationHeader) -> "RequestBuilderImpl":  # noqa: N802
        self.authorizationHeader = header
        return self

    def build(self, callId) -> Request:  # noqa: N802
        # 请求行
        if self.requestLine is None:
            requestLine: Any = self.sipFactory.createAddressFactory().createSipURI(
                self.user, self.host + ":" + str(self.port)
            )
        else:
            requestLine = self.requestLine

        # callid
        callIdHeader = callId  # noqa: N806

        # Forwards
        maxForwards = self.sipFactory.createHeaderFactory().createMaxForwardsHeader(70)  # noqa: N806

        # ceq
        cSeqHeader = self.sipFactory.createHeaderFactory().createCSeqHeader(self.cSeq, self.method)  # noqa: N806
        request = self.sipFactory.createMessageFactory().createRequest(
            requestLine,
            self.method,
            callIdHeader,
            cSeqHeader,
            self.fromHeader,
            self.toHeader,
            self.viaHeaders,
            maxForwards,
        )
        # Authorization
        if self.authorizationHeader is not None:
            request.addHeader(self.authorizationHeader)
        # Contact
        if self.contactHeader is not None:
            request.addHeader(self.contactHeader)
        # Subject
        if self.subjectHeader is not None:
            request.addHeader(self.subjectHeader)
        # Content
        if self.content is not None:
            request.setContent(self.content, self.contentTypeHeader)

        return request
