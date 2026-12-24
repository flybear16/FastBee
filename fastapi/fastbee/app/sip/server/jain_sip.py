"""The javax.sip API as this batch's SIP sending uses it (jain-sip-ri 1.3.0-91).

The port models the objects the backend hands the provider: the header beans, the Request, the
factories that build them, the ClientTransaction and its Dialog, and the NullSipProvider the
SipLayer answers with while ``sip.enabled`` is false — whose ``getNewCallId`` returns null, so
``MessageFactoryImpl.createRequest`` raises the ParseException the oracle logs:

    Caused by: java.text.ParseException: JAIN-SIP Exception, some parameters are missing,
    unable to create the request

Sneaky-thrown through the CGLIB proxy of a controller action that declares no checked
exceptions, that ParseException arrives as an UndclaredThrowableException whose message is
null; the port raises it the same way, with ``message = None`` (fastbee.web.errors), so the
response is the same ``{"msg":null,"code":500}`` the RuntimeException handler writes.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastbee.web.errors import JavaError

log = logging.getLogger("fastbee")


class SipException(JavaError):
    """javax.sip.SipException."""

    def __init__(self, message: str | None = None):
        super().__init__(None, "javax.sip.SipException")  # getMessage() after the proxy wrap


class ParseException(JavaError):
    """java.text.ParseException, as it arrives from createRequest: the message Java's
    UndclaredThrowableException hides, so e.getMessage() is null in the handler."""

    def __init__(self, message: str | None = None):
        super().__init__(None, "java.text.ParseException")


class InvalidArgumentException(JavaError):
    """javax.sip.InvalidArgumentException."""

    def __init__(self, message: str | None = None):
        super().__init__(None, "javax.sip.InvalidArgumentException")


class PeerUnavailableException(JavaError):
    """javax.sip.PeerUnavailableException."""

    def __init__(self, message: str | None = None):
        super().__init__(None, "javax.sip.PeerUnavailableException")


class TransactionUnavailableException(JavaError):
    """javax.sip.TransactionUnavailableException."""

    def __init__(self, message: str | None = None):
        super().__init__(None, "javax.sip.TransactionUnavailableException")


class Header:
    """A SIP header: a name and the string jain-sip would render."""

    def __init__(self, name: str, value: str) -> None:
        self.name = name
        self.value = value

    def __str__(self) -> str:
        return f"{self.name}: {self.value}"

    def getName(self) -> str:  # noqa: N802
        return self.name


class CallIdHeader(Header):
    def __init__(self, call_id: str | None) -> None:
        super().__init__("Call-ID", call_id if call_id is not None else "")

    def getCallId(self) -> str:  # noqa: N802
        return self.value


class ViaHeader(Header):
    def __init__(self, host: str, port: int, transport: str, branch: str | None = None) -> None:
        sent_by = f"{host}:{port}" if port > 0 else host
        value = f"SIP/2.0/{transport} {sent_by}"
        if branch:
            value += f";branch={branch}"
        super().__init__("Via", value)
        self.host = host
        self.port = port
        self.transport = transport

    def setRPort(self) -> None:  # noqa: N802
        self.value += ";rport"


class FromHeader(Header):
    def __init__(self, address: "Address", tag: str | None) -> None:
        value = str(address) + (f";tag={tag}" if tag else "")
        super().__init__("From", value)
        self.address = address


class ToHeader(Header):
    def __init__(self, address: "Address", tag: str | None) -> None:
        value = str(address) + (f";tag={tag}" if tag else "")
        super().__init__("To", value)
        self.address = address


class CSeqHeader(Header):
    def __init__(self, seq: int, method: str) -> None:
        super().__init__("CSeq", f"{seq} {method}")
        self.seq = seq
        self.method = method


class MaxForwardsHeader(Header):
    def __init__(self, forwards: int) -> None:
        super().__init__("Max-Forwards", str(forwards))


class ContactHeader(Header):
    def __init__(self, address: "Address") -> None:
        super().__init__("Contact", str(address))
        self.address = address


class SubjectHeader(Header):
    def __init__(self, subject: str | None) -> None:
        super().__init__("Subject", subject if subject is not None else "")


class ContentTypeHeader(Header):
    def __init__(self, content_type: str, content_subtype: str) -> None:
        super().__init__("Content-Type", f"{content_type}/{content_subtype}")


class ExpiresHeader(Header):
    def __init__(self, expires: int) -> None:
        super().__init__("Expires", str(expires))


class EventHeader(Header):
    def __init__(self, event_type: str) -> None:
        super().__init__("Event", event_type)


class AuthorizationHeader(Header):
    def __init__(self, value: str) -> None:
        super().__init__("Authorization", value)


class SipURI:
    def __init__(self, user: str | None, host: str | None) -> None:
        self.user = user
        self.host = host

    def __str__(self) -> str:
        return "sip:" + (f"{self.user}@" if self.user else "") + java_text(self.host)

    def getUser(self) -> str | None:  # noqa: N802
        return self.user


def java_text(value: Any) -> str:
    from fastbee.web.text import java_str

    return java_str(value)


class Address:
    def __init__(self, uri: SipURI) -> None:
        self.uri = uri

    def __str__(self) -> str:
        return f"<{self.uri}>"

    def getURI(self) -> SipURI:  # noqa: N802
        return self.uri


class Request:
    """javax.sip.message.Request: the request line, the headers in the order they were set and
    the content the backend wrote into it."""

    INVITE = "INVITE"
    BYE = "BYE"
    MESSAGE = "MESSAGE"
    NOTIFY = "NOTIFY"
    SUBSCRIBE = "SUBSCRIBE"

    def __init__(self) -> None:
        self.requestLine: SipURI | None = None  # noqa: N806
        self.method: str | None = None
        self.headers: list[Header] = []
        self.content: bytes | None = None
        self.contentType: ContentTypeHeader | None = None  # noqa: N806

    def __str__(self) -> str:
        lines = [f"{self.method} {self.requestLine} SIP/2.0"]
        lines += [str(header) for header in self.headers]
        if self.contentType is not None:
            lines.append(f"Content-Length: {len(self.content) if self.content else 0}")
        return "\n".join(lines)

    def addHeader(self, header: Header | None) -> None:  # noqa: N802
        if header is None:
            raise NullPointerExceptionHeader()
        self.headers.append(header)

    def setContent(self, content, content_type: ContentTypeHeader | None) -> None:  # noqa: N802
        self.content = content if isinstance(content, bytes) else java_text(content).encode("GB2312")
        self.contentType = content_type
        if content_type is not None:
            self.addHeader(content_type)

    def getRawContent(self) -> bytes | None:  # noqa: N802
        return self.content

    def getMethod(self) -> str | None:
        return self.method


class NullPointerExceptionHeader(JavaError):
    """SIPMessage.addHeader(null): gov.nist throws a NullPointerException for a null header."""

    def __init__(self) -> None:
        super().__init__(None, "java.lang.NullPointerException")


class Dialog:
    """A dialog, with the call id of the transaction that opened it."""

    def __init__(self, call_id: str | None) -> None:
        self.callId = call_id

    def getCallId(self) -> CallIdHeader:  # noqa: N802
        return CallIdHeader(self.callId)

    def sendRequest(self, client_transaction: "ClientTransaction") -> None:
        from fastbee.app.sip.server import transport

        transport.send(self.callId, client_transaction.request)


class ClientTransaction:
    """The transaction the provider keeps: its request, its dialog.  ``sendRequest`` is the
    hand-off to the provider, which the port's transport seam takes (a later unit sends)."""

    def __init__(self, request: Request, call_id: str | None) -> None:
        self.request = request
        self.dialog = Dialog(call_id) if call_id is not None else None

    def sendRequest(self) -> None:  # noqa: N802
        from fastbee.app.sip.server import transport

        transport.send(self.dialog.callId if self.dialog is not None else None, self.request)


class SipFactory:
    """SipFactory.getInstance(): the address, header and message factories behind it."""

    _instance: "SipFactory | None" = None

    def __init__(self) -> None:
        self.pathName: str | None = None  # noqa: N806

    @classmethod
    def getInstance(cls) -> "SipFactory":  # noqa: N802
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def setPathName(self, path_name: str) -> None:  # noqa: N802
        self.pathName = path_name

    def createAddressFactory(self) -> "AddressFactory":  # noqa: N802
        return AddressFactory()

    def createHeaderFactory(self) -> "HeaderFactory":  # noqa: N802
        return HeaderFactory()

    def createMessageFactory(self) -> "MessageFactory":  # noqa: N802
        return MessageFactory()


class AddressFactory:
    def createSipURI(self, user: str | None, host: str | None) -> SipURI:  # noqa: N802
        return SipURI(user, host)

    def createAddress(self, uri: SipURI) -> Address:
        return Address(uri)


class HeaderFactory:
    def createViaHeader(self, host, port, transport, branch) -> ViaHeader:  # noqa: N802
        return ViaHeader(host, port, transport, branch)

    def createFromHeader(self, address: Address, tag: str | None) -> FromHeader:  # noqa: N802
        return FromHeader(address, tag)

    def createToHeader(self, address: Address, tag: str | None) -> ToHeader:  # noqa: N802
        return ToHeader(address, tag)

    def createContactHeader(self, address: Address) -> ContactHeader:  # noqa: N802
        return ContactHeader(address)

    def createSubjectHeader(self, subject: str | None) -> SubjectHeader:  # noqa: N802
        return SubjectHeader(subject)

    def createContentTypeHeader(  # noqa: N802
        self, content_type: str, content_subtype: str
    ) -> ContentTypeHeader:
        return ContentTypeHeader(content_type, content_subtype)

    def createMaxForwardsHeader(self, forwards: int) -> MaxForwardsHeader:  # noqa: N802
        return MaxForwardsHeader(forwards)

    def createCSeqHeader(self, seq: int, method: str) -> CSeqHeader:  # noqa: N802
        return CSeqHeader(seq, method)

    def createCallIdHeader(self, call_id: str | None) -> CallIdHeader:  # noqa: N802
        return CallIdHeader(call_id)

    def createExpiresHeader(self, expires: int) -> ExpiresHeader:  # noqa: N802
        return ExpiresHeader(expires)

    def createEventHeader(self, event_type: str) -> EventHeader:  # noqa: N802
        return EventHeader(event_type)

    def getNewCallId(self) -> CallIdHeader:  # noqa: N802
        return CallIdHeader(_new_call_id())


class MessageFactory:
    def createRequest(  # noqa: N802
        self,
        request_line,
        method,
        call_id: CallIdHeader | None,
        c_seq: CSeqHeader | None,
        from_header: FromHeader | None,
        to_header: ToHeader | None,
        via: list | None,
        max_forwards: MaxForwardsHeader | None,
    ) -> Request:
        """gov.nist.javax.sip.message.MessageFactoryImpl.createRequest: a null among the mandatory
        arguments is the ParseException of MessageFactoryImpl.java:237."""
        if (
            request_line is None
            or method is None
            or call_id is None
            or c_seq is None
            or from_header is None
            or to_header is None
            or via is None
            or max_forwards is None
        ):
            raise ParseException(
                "JAIN-SIP Exception, some parameters are missing, unable to create the request"
            )
        request = Request()
        request.requestLine = request_line
        request.method = method
        request.headers = [call_id, c_seq, from_header, to_header, *via, max_forwards]
        return request


def _new_call_id() -> str:
    """What a live SipProvider's getNewCallId generates: a random call id of this stack."""
    return uuid.uuid4().hex


class NullSipProvider:
    """com.fastbee.sip.server.NullSipProvider, the provider while the SIP listener is disabled:
    every factory question is answered with null, so the flows die at their first use of it."""

    def addSipListener(self, listener) -> None:  # noqa: N802
        pass

    def removeSipListener(self, listener) -> None:  # noqa: N802
        pass

    def getNewCallId(self) -> None:  # noqa: N802
        return None

    def getNewClientTransaction(self, request: Request):  # noqa: N802
        return None

    def getNewDialog(self, transaction):  # noqa: N802
        return None

    def sendRequest(self, request: Request) -> None:  # noqa: N802
        pass

    def sendResponse(self, response) -> None:  # noqa: N802
        pass
