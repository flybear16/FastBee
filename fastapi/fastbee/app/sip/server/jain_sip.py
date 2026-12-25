"""The javax.sip API and the slice of jain-sip-ri 1.3.0-91 the backend runs on.

The port models the objects the backend hands the provider: the header beans, the Request and the
Response, the factories that build them, the transactions and their dialogs, and the
NullSipProvider the SipLayer answers with while ``sip.enabled`` is false — whose ``getNewCallId``
returns null, so ``MessageFactoryImpl.createRequest`` raises the ParseException the oracle logs:

    Caused by: java.text.ParseException: JAIN-SIP Exception, some parameters are missing,
    unable to create the request

Sneaky-thrown through the CGLIB proxy of a controller action that declares no checked
exceptions, that ParseException arrives as an UndeclaredThrowableException whose message is
null; the port raises it the same way, with ``message = None`` (fastbee.web.errors), so the
response is the same ``{"msg":null,"code":500}`` the RuntimeException handler writes.

A message is encoded the way jain-sip encodes it: the start line, every header in the order it
was attached (a Via prints rport, branch and received in that order whatever order they came
in), ``Content-Length``, an empty line, the content.  A header the stack received is kept as it
came and parsed where a handler asks for its parts.
"""

from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time
import uuid
from typing import Any

from fastbee.web.errors import JavaError

log = logging.getLogger("fastbee")

_branch_signature: str | None = None
_branch_counter = 0


class SipException(JavaError):
    """javax.sip.SipException."""

    def __init__(self, message: str | None = None):
        super().__init__(message, "javax.sip.SipException")


class ParseException(JavaError):
    """java.text.ParseException, as it arrives from createRequest: the message Java's
    UndeclaredThrowableException hides, so e.getMessage() is null in the handler."""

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
        super().__init__(message, "javax.sip.TransactionUnavailableException")


class TransactionAlreadyExistsException(JavaError):
    """javax.sip.TransactionAlreadyExistsException."""

    def __init__(self, message: str | None = None):
        super().__init__(message, "javax.sip.TransactionAlreadyExistsException")


class NullPointerExceptionHeader(JavaError):
    """SIPMessage.addHeader(null): gov.nist throws a NullPointerException for a null header."""

    def __init__(self) -> None:
        super().__init__(None, "java.lang.NullPointerException")


# The compact forms RFC 3261 §20 names, as jain-sip's nameTable knows them.
COMPACT_NAMES = {
    "v": "Via",
    "f": "From",
    "t": "To",
    "i": "Call-ID",
    "m": "Contact",
    "l": "Content-Length",
    "c": "Content-Type",
    "s": "Subject",
    "k": "Supported",
    "o": "Event",
    "u": "Allow-Events",
    "a": "Accept",
    "e": "Content-Encoding",
    "r": "Refer-To",
    "b": "Refer-By",
    "j": "Reject-Contact",
    "d": "Request-Disposition",
    "x": "Session-Expires",
    "y": "Identity",
    "n": "Identity-Info",
}
_LONG_NAMES = {name.lower(): name for name in COMPACT_NAMES.values()}


def canonical_name(name: str) -> str:
    """The long form a header is looked up by, whatever form the wire carried."""
    key = name.strip().lower()
    if key in COMPACT_NAMES:
        return COMPACT_NAMES[key]
    return _LONG_NAMES.get(key, name.strip())


class Header:
    """A SIP header: the name as it came or was built and the value jain-sip would render."""

    def __init__(self, name: str, value: str) -> None:
        self.name = name
        self.value = value

    def __str__(self) -> str:
        return f"{self.name}: {self.value}"

    def getName(self) -> str:  # noqa: N802
        return self.name

    def encode(self) -> str:
        return f"{self.name}: {self.value}"


def _params(value: str) -> list[tuple[str, str | None]]:
    """The ``;name=value`` parameters of a header value, quoted values unquoted: (name, value),
    a value of None for a flag."""
    out = []
    for match in re.finditer(r";\s*([^;=\s]+)(?:\s*=\s*(?:\"([^\"]*)\"|([^;\s]+)))?", value):
        out.append((match.group(1), match.group(2) if match.group(2) is not None else match.group(3)))
    return out


def _auth_params(text: str) -> list[tuple[str, str | None]]:
    """The comma-separated auth-param list of a credentials header (RFC 3261 §25):
    token EQUAL (quoted-string | token), quoted strings unquoted."""
    out = []
    for match in re.finditer(r"(?:^|,)\s*([\w-]+)\s*=\s*(?:\"([^\"]*)\"|([^,\s]+))", text):
        out.append((match.group(1), match.group(2) if match.group(2) is not None else match.group(3)))
    return out


def _param(value: str, key: str) -> str | None:
    for name, found in _params(value):
        if name.lower() == key.lower():
            return found if found is not None else ""
    return None


class CallIdHeader(Header):
    def __init__(self, call_id: str | None) -> None:
        super().__init__("Call-ID", call_id if call_id is not None else "")

    def getCallId(self) -> str:  # noqa: N802
        return self.value

    def setCallId(self, call_id: str) -> None:  # noqa: N802
        self.value = call_id

    @classmethod
    def parse(cls, name: str, value: str) -> "CallIdHeader":
        header = cls(value.strip().split("@", 1)[0] + ("@" + value.strip().split("@", 1)[1] if "@" in value else ""))
        header.name, header.value = name, value.strip()
        return header


class ViaHeader(Header):
    """ViaHeaderImpl: the sent-by and the transport, then the parameters in the order they were
    added — the wire's order for a parsed one; the stack fills rport and received in place and
    appends a received it had to add.  The sent-by port prints unless it is 5060 or absent."""

    def __init__(self, host: str, port: int, transport: str, branch: str | None = None) -> None:
        self.host = host
        self.port = port
        self.transport = transport
        self.branch = branch
        self.received: str | None = None  # getReceived()
        self.rport: int = -1  # getRPort(): -1 until the stack fills it
        self.rport_flag = False
        self.others: dict[str, str] = {}  # the other parameters as written, by lower-case name
        self.order: list[str] = []  # every parameter's lower-case name, in its place
        if branch is not None:
            self.order.append("branch")
        super().__init__("Via", self.render())

    def _place(self, name: str) -> None:
        if name not in self.order:
            self.order.append(name)

    def render(self) -> str:
        sent_by = self.host if not self.port or self.port == 5060 else f"{self.host}:{self.port}"
        value = f"SIP/2.0/{self.transport} {sent_by}"
        for name in self.order:
            if name == "rport":
                value += ";rport" if self.rport == -1 else f";rport={self.rport}"
            elif name == "branch":
                value += f";branch={self.branch}"
            elif name == "received":
                value += f";received={self.received}"
            else:
                value += ";" + self.others[name]
        return value

    def _refresh(self) -> None:
        self.value = self.render()

    def setRPort(self) -> None:  # noqa: N802
        self._place("rport")
        self.rport_flag = True
        self._refresh()

    def getRPort(self) -> int:  # noqa: N802
        return self.rport

    def setRPortValue(self, port: int) -> None:  # noqa: N802
        self._place("rport")
        self.rport_flag, self.rport = True, port
        self._refresh()

    def getReceived(self) -> str | None:  # noqa: N802
        return self.received

    def setReceived(self, received: str) -> None:  # noqa: N802
        self._place("received")
        self.received = received
        self._refresh()

    def getHost(self) -> str:  # noqa: N802
        return self.host

    def getPort(self) -> int:  # noqa: N802
        return self.port or 5060

    def getTransport(self) -> str:  # noqa: N802
        return self.transport

    def getBranch(self) -> str | None:  # noqa: N802
        return self.branch

    def setBranch(self, branch: str) -> None:  # noqa: N802
        self._place("branch")
        self.branch = branch
        self._refresh()

    @classmethod
    def parse(cls, name: str, value: str) -> "ViaHeader":
        match = re.match(r"\s*SIP/2.0/(\S+)\s+([^\s;]+)(.*)", value, re.DOTALL)
        if match is None:
            raise ValueError(value)
        transport, sent_by, rest = match.group(1), match.group(2), match.group(3)
        host, port = sent_by, 0
        host_match = re.match(r"(.+):(\d+)$", sent_by)
        if host_match:
            host, port = host_match.group(1), int(host_match.group(2))
        header = cls(host, port, transport, None)
        header.name = name
        for key, found in _params(rest):
            lower = key.lower()
            header._place(lower)
            if lower == "branch":
                header.branch = found
            elif lower == "received":
                header.received = found
            elif lower == "rport":
                header.rport_flag = True
                header.rport = int(found) if found not in (None, "") else -1
            else:
                header.others[lower] = f"{key}={found}" if found is not None else key
        header._refresh()
        return header


class FromHeader(Header):
    def __init__(self, address: "Address", tag: str | None) -> None:
        value = str(address) + (f";tag={tag}" if tag else "")
        super().__init__("From", value)
        self.address = address
        self.tag = tag

    def getTag(self) -> str | None:  # noqa: N802
        return self.tag

    def setTag(self, tag: str) -> None:  # noqa: N802
        self.tag = tag
        self.value = str(self.address) + f";tag={tag}"

    def getAddress(self) -> "Address":  # noqa: N802
        return self.address

    @classmethod
    def parse(cls, name: str, value: str) -> "FromHeader":
        display, uri, tag = _split_address(value)
        header = cls(Address(SipURI.parse(uri)), tag)
        header.name, header.value = name, value.strip()
        header.display = display  # noqa: N815
        return header


class ToHeader(FromHeader):
    def __init__(self, address: "Address", tag: str | None) -> None:
        super().__init__(address, tag)
        self.name = "To"

    @classmethod
    def parse(cls, name: str, value: str) -> "ToHeader":
        display, uri, tag = _split_address(value)
        header = cls(Address(SipURI.parse(uri)), tag)
        header.name, header.value = name, value.strip()
        header.display = display  # noqa: N815
        return header


def _split_address(value: str) -> tuple[str | None, str, str | None]:
    """display name, the uri between < > (or bare), and the tag of a From/To value."""
    value = value.strip()
    tag = _param(";" + value.split(">", 1)[1] if ">" in value else ";" + value, "tag") if "tag=" in value else None
    match = re.search(r"<([^>]*)>", value)
    if match:
        display = value[: match.start()].strip().strip('"') or None
        return display, match.group(1), tag
    uri = re.split(r"\s*;", value, maxsplit=1)[0]
    return None, uri, tag


class CSeqHeader(Header):
    def __init__(self, seq: int, method: str) -> None:
        super().__init__("CSeq", f"{seq} {method}")
        self.seq = seq
        self.method = method

    def getSeqNumber(self) -> int:  # noqa: N802
        return self.seq

    def getMethod(self) -> str:  # noqa: N802
        return self.method

    @classmethod
    def parse(cls, name: str, value: str) -> "CSeqHeader":
        seq, method = value.strip().split(None, 1)
        header = cls(int(seq), method.strip())
        header.name = name
        return header


class MaxForwardsHeader(Header):
    def __init__(self, forwards: int) -> None:
        super().__init__("Max-Forwards", str(forwards))
        self.forwards = forwards

    def getMaxForwards(self) -> int:  # noqa: N802
        return self.forwards

    @classmethod
    def parse(cls, name: str, value: str) -> "MaxForwardsHeader":
        header = cls(int(value.strip()))
        header.name = name
        return header


class ContactHeader(Header):
    def __init__(self, address: "Address") -> None:
        super().__init__("Contact", str(address))
        self.address = address

    def getAddress(self) -> "Address":  # noqa: N802
        return self.address

    @classmethod
    def parse(cls, name: str, value: str) -> "ContactHeader":
        display, uri, _tag = _split_address(value.split(",", 1)[0])
        header = cls(Address(SipURI.parse(uri)))
        header.name, header.value = name, value.strip()
        return header


class SubjectHeader(Header):
    def __init__(self, subject: str | None) -> None:
        super().__init__("Subject", subject if subject is not None else "")


class ContentTypeHeader(Header):
    def __init__(self, content_type: str, content_subtype: str, charset: str | None = None) -> None:
        value = f"{content_type}/{content_subtype}"
        if charset is not None:
            value += f";charset={charset}"
        super().__init__("Content-Type", value)
        self.content_type = content_type
        self.content_subtype = content_subtype
        self.charset = charset

    def getContentType(self) -> str:  # noqa: N802
        return self.content_type

    def getContentSubType(self) -> str:  # noqa: N802
        return self.content_subtype

    def getCharset(self) -> str | None:  # noqa: N802
        """getParameter("charset")."""
        if self.charset is not None:
            return self.charset
        return _param(self.value, "charset")

    @classmethod
    def parse(cls, name: str, value: str) -> "ContentTypeHeader":
        media = value.split(";", 1)[0].strip()
        content_type, _, content_subtype = media.partition("/")
        header = cls(content_type, content_subtype, _param(value, "charset"))
        header.name = name
        return header


class ExpiresHeader(Header):
    def __init__(self, expires: int) -> None:
        super().__init__("Expires", str(expires))
        self.expires = expires

    def getExpires(self) -> int:  # noqa: N802
        return self.expires

    @classmethod
    def parse(cls, name: str, value: str) -> "ExpiresHeader":
        header = cls(int(value.strip().split(";")[0]))
        header.name = name
        return header


class EventHeader(Header):
    def __init__(self, event_type: str) -> None:
        super().__init__("Event", event_type)
        self.event_type = event_type

    def getEventType(self) -> str:  # noqa: N802
        return self.event_type

    @classmethod
    def parse(cls, name: str, value: str) -> "EventHeader":
        header = cls(value.split(";", 1)[0].strip())
        header.name, header.value = name, value.strip()
        return header


class AuthorizationHeader(Header):
    """AuthorizationHeaderImpl: the scheme and the digest parameters, whichever order they
    came in (getParameter answers by name)."""

    def __init__(self, value: str) -> None:
        super().__init__("Authorization", value)
        self.scheme, _, rest = value.strip().partition(" ")
        self.parameters: dict[str, str] = {}
        for key, found in _auth_params(rest):
            self.parameters[key.lower()] = found if found is not None else ""

    def getScheme(self) -> str:  # noqa: N802
        return self.scheme

    def getParameter(self, key: str) -> str | None:  # noqa: N802
        return self.parameters.get(key.lower())

    def getUsername(self) -> str | None:  # noqa: N802
        return self.parameters.get("username")

    def getRealm(self) -> str | None:  # noqa: N802
        return self.parameters.get("realm")

    def getNonce(self) -> str | None:  # noqa: N802
        return self.parameters.get("nonce")

    def getURI(self) -> str | None:  # noqa: N802
        return self.parameters.get("uri")

    def getResponse(self) -> str | None:  # noqa: N802
        return self.parameters.get("response")

    def getQop(self) -> str | None:  # noqa: N802
        return self.parameters.get("qop")

    def getCNonce(self) -> str | None:  # noqa: N802
        return self.parameters.get("cnonce")

    def getNonceCount(self) -> int:  # noqa: N802
        """nc as an int, -1 when absent."""
        count = self.parameters.get("nc")
        return -1 if count in (None, "") else int(count, 16)

    @classmethod
    def parse(cls, name: str, value: str) -> "AuthorizationHeader":
        header = cls(value.strip())
        header.name = name
        return header


class WWWAuthenticateHeader(Header):
    """WWWAuthenticateHeaderImpl: setParameter keeps the insertion order; a value quoted by the
    grammar's QUOTED_STRING list (realm, nonce, opaque, ...) is written quoted, the others bare."""

    QUOTED = {"realm", "nonce", "opaque", "domain", "nextnonce", "qop", "cnonce", "username", "uri", "response"}

    def __init__(self, scheme: str = "Digest") -> None:
        super().__init__("WWW-Authenticate", scheme)
        self.scheme = scheme
        self.parameters: list[tuple[str, str]] = []

    def getParameter(self, key: str) -> str | None:  # noqa: N802
        for name, value in self.parameters:
            if name.lower() == key.lower():
                return value
        return None

    def setParameter(self, key: str, value: str) -> None:  # noqa: N802
        self.parameters.append((key, value))
        parts = [
            f'{name}="{found}"' if name.lower() in self.QUOTED else f"{name}={found}"
            for name, found in self.parameters
        ]
        self.value = self.scheme + " " + ",".join(parts) if parts else self.scheme


class DateHeader(Header):
    def __init__(self, date: str) -> None:
        super().__init__("Date", date)
        self.date = date

    def getDate(self) -> str:  # noqa: N802
        return self.date


class GenericHeader(Header):
    """Any other header, kept as it came: User-Agent, Allow, Route, Record-Route..."""

    def __init__(self, name: str, value: str) -> None:
        super().__init__(name, value)


class SipURI:
    """javax.sip.address.SipURI: sip:[user@]host[:port][;parameters] — the port printed unless
    it is 5060, a host given as ``host:port`` kept as it was built."""

    def __init__(self, user: str | None, host: str | None, parameters: str | None = None, port: int | None = None) -> None:
        self.user = user
        self.host = host
        self.port = port
        self.parameters = parameters

    def __str__(self) -> str:
        host = java_text(self.host)
        if self.port is not None:
            host = f"{self.host}:{self.port}" if self.port != 5060 else str(self.host)
        text = "sip:" + (f"{self.user}@" if self.user else "") + host
        if self.parameters:
            text += self.parameters if self.parameters.startswith(";") else f";{self.parameters}"
        return text

    def getUser(self) -> str | None:  # noqa: N802
        return self.user

    def getHost(self) -> str:  # noqa: N802
        if self.port is not None:
            return str(self.host)
        host, _, port = str(self.host).rpartition(":")
        return host if port.isdigit() else str(self.host)

    def getPort(self) -> int:  # noqa: N802
        if self.port is not None:
            return self.port
        host, _, port = str(self.host).rpartition(":")
        return int(port) if port.isdigit() else 5060

    def setHost(self, host: str) -> None:  # noqa: N802
        self.host = host

    def setPort(self, port: int) -> None:  # noqa: N802
        self.port = port

    @classmethod
    def parse(cls, text: str) -> "SipURI":
        match = re.match(r"\s*(?:sips?):(?://)?([^\s;]+)(.*)", text, re.DOTALL)
        if match is None:
            raise ValueError(text)
        user_host, parameters = match.group(1), match.group(2).strip()
        user, _, host = user_host.rpartition("@") if "@" in user_host else (None, None, user_host)
        port = None
        host_match = re.match(r"(.+):(\d+)$", host)
        if host_match:
            host, port = host_match.group(1), int(host_match.group(2))
        return cls(user or None, host, parameters or None, port)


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


_TYPED = {
    "Via": ViaHeader,
    "From": FromHeader,
    "To": ToHeader,
    "CSeq": CSeqHeader,
    "Call-ID": CallIdHeader,
    "Expires": ExpiresHeader,
    "Content-Type": ContentTypeHeader,
    "Authorization": AuthorizationHeader,
    "Contact": ContactHeader,
    "Event": EventHeader,
    "Max-Forwards": MaxForwardsHeader,
}
TYPED_HEADERS = tuple(_TYPED)


class Message:
    """javax.sip.message.Message: the headers in the order they came or were attached, and the
    content.  getHeader answers the typed header a handler reads a part of, parsing the value it
    carries on the wire when it was received."""

    def __init__(self) -> None:
        self.headers: list[Header] = []
        self.content: bytes | None = None
        self.contentType: ContentTypeHeader | None = None  # noqa: N815
        self.peer: tuple[str, int] | None = None  # where it came from (the datagram's source)
        self._parsed: dict[int, Header] = {}

    def addHeader(self, header: Header | None) -> None:  # noqa: N802
        if header is None:
            raise NullPointerExceptionHeader()
        self.headers.append(header)
        self._parsed.clear()

    def getHeader(self, name: str) -> Header | None:  # noqa: N802
        for header in self.getHeaders(name):
            return header
        return None

    def getHeaders(self, name: str) -> list[Header]:  # noqa: N802
        wanted = canonical_name(name)
        out = []
        for index, header in enumerate(self.headers):
            if canonical_name(header.name) != wanted:
                continue
            typed = self._typed(index, header)
            if typed is not None:
                out.append(typed)
        return out

    def _typed(self, index: int, header: Header) -> Header | None:
        if index in self._parsed:
            return self._parsed[index]
        parser = _TYPED.get(canonical_name(header.name))
        if parser is not None and not isinstance(header, parser):
            try:
                typed = parser.parse(header.name, header.value)
            except (ValueError, TypeError, AttributeError):
                return None  # jain-sip refuses a value it cannot parse; the handler sees no header
            self._parsed[index] = typed
            self.headers[index] = typed
            return typed
        return header

    def setHeader(self, header: Header) -> None:  # noqa: N802
        """SIPMessage.setHeader: the header replaces every one of its type, or is attached."""
        if header is None:
            raise NullPointerExceptionHeader()
        self.removeHeader(header.name)
        self.addHeader(header)

    def removeHeader(self, name: str, top_only: bool = False) -> None:  # noqa: N802
        wanted = canonical_name(name)
        kept = [h for h in self.headers if canonical_name(h.name) != wanted]
        if top_only and len(kept) != len(self.headers):
            kept = [h for h in self.headers if canonical_name(h.name) == wanted][1:] + kept
            kept.sort(key=self.headers.index)  # keep the wire order of what stays
        self.headers = kept
        self._parsed.clear()

    def setContent(self, content, content_type: ContentTypeHeader | None) -> None:  # noqa: N802
        if content is None:
            self.content = None
        elif isinstance(content, bytes):
            self.content = content
        else:
            self.content = java_text(content).encode("GB2312")
        self.contentType = content_type
        if content_type is not None:
            self.removeHeader("Content-Type")
            self.addHeader(content_type)

    def getRawContent(self) -> bytes | None:  # noqa: N802
        return self.content

    def getContent(self, charset: str | None = None) -> str | None:  # noqa: N802
        if self.content is None:
            return None
        charset = charset or (self.contentType.getCharset() if self.contentType else None) or "UTF-8"
        return self.content.decode(charset, "replace")

    def getContentLength(self) -> int:  # noqa: N802
        return 0 if self.content is None else len(self.content)

    def getContentEncoding(self) -> str | None:  # noqa: N802
        return self.contentType.getCharset() if self.contentType is not None else None

    def _header_lines(self) -> list[str]:
        lines = [header.encode() for header in self.headers]
        if not any(canonical_name(h.name) == "Content-Length" for h in self.headers):
            lines.append(f"Content-Length: {self.getContentLength()}")
        return lines

    def encode(self) -> bytes:
        lines = self._start_line() + self._header_lines()
        text = "\r\n".join(lines) + "\r\n\r\n"
        return text.encode("utf-8") + (self.content or b"")

    def _start_line(self) -> list[str]:
        raise NotImplementedError

    def __str__(self) -> str:
        return self._start_line()[0] + "\n" + "\n".join(self._header_lines())


class Request(Message):
    """javax.sip.message.Request: the request line, the headers in the order they were set and
    the content the backend wrote into it."""

    INVITE = "INVITE"
    ACK = "ACK"
    BYE = "BYE"
    CANCEL = "CANCEL"
    REGISTER = "REGISTER"
    OPTIONS = "OPTIONS"
    INFO = "INFO"
    MESSAGE = "MESSAGE"
    NOTIFY = "NOTIFY"
    SUBSCRIBE = "SUBSCRIBE"

    def __init__(self) -> None:
        super().__init__()
        self.requestLine: SipURI | None = None  # noqa: N815
        self.method: str | None = None

    def _start_line(self) -> list[str]:
        return [f"{self.method} {self.requestLine} SIP/2.0"]

    def getMethod(self) -> str | None:  # noqa: N802
        return self.method

    def getRequestURI(self) -> SipURI | None:  # noqa: N802
        return self.requestLine

    def setRequestURI(self, uri: SipURI) -> None:  # noqa: N802
        self.requestLine = uri


REASON_PHRASES = {  # gov.nist.javax.sip.message.SIPResponse.getReasonPhrase
    100: "Trying", 180: "Ringing", 181: "Call is being forwarded", 182: "Queued", 183: "Session progress", 200: "OK",
    202: "Accepted", 300: "Multiple choices", 301: "Moved permanently", 302: "Moved Temporarily", 305: "Use proxy",
    380: "Alternative service", 400: "Bad request", 401: "Unauthorized", 402: "Payment required", 403: "Forbidden",
    404: "Not found", 405: "Method not allowed", 406: "Not acceptable", 407: "Proxy Authentication required",
    408: "Request timeout", 410: "Gone", 412: "Conditional request failed", 413: "Request entity too large",
    414: "Request-URI too large", 415: "Unsupported media type", 416: "Unsupported URI Scheme", 420: "Bad extension",
    421: "Etension Required", 423: "Interval too brief", 480: "Temporarily Unavailable",
    481: "Call leg/Transaction does not exist", 482: "Loop detected", 483: "Too many hops", 484: "Address incomplete",
    485: "Ambiguous", 486: "Busy here", 487: "Request Terminated", 488: "Not Acceptable here", 489: "Bad Event",
    491: "Request Pending", 493: "Undecipherable", 500: "Server Internal Error", 501: "Not implemented",
    502: "Bad gateway", 503: "Service unavailable", 504: "Gateway timeout", 505: "SIP version not supported",
    513: "Message Too Large", 600: "Busy everywhere", 603: "Decline", 604: "Does not exist anywhere",
    606: "Session Not acceptable",
}
# The headers MessageFactoryImpl.createResponse takes over from the request, in this order.
_RESPONSE_COPIES = ("CSeq", "Call-ID", "From", "To", "Via", "Record-Route")


class Response(Message):
    """javax.sip.message.Response."""

    OK = 200
    TRYING = 100
    MULTIPLE_CHOICES = 300
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    UNSUPPORTED_MEDIA_TYPE = 415

    def __init__(self) -> None:
        super().__init__()
        self.statusCode: int | None = None  # noqa: N815
        self.reasonPhrase: str | None = None  # noqa: N815
        self.request: Request | None = None

    def _start_line(self) -> list[str]:
        return [f"SIP/2.0 {self.statusCode}{f' {self.reasonPhrase}' if self.reasonPhrase else ''}"]

    def getStatusCode(self) -> int:  # noqa: N802
        return self.statusCode

    def getReasonPhrase(self) -> str | None:  # noqa: N802
        return self.reasonPhrase

    def setReasonPhrase(self, phrase: str) -> None:  # noqa: N802
        self.reasonPhrase = phrase


class Dialog:
    """A dialog: the call id, the two tags, the sequence numbers and the targets, with the
    requests jain-sip builds inside it."""

    def __init__(self, call_id: str | None) -> None:
        self.callId = call_id  # noqa: N815
        self.localTag: str | None = None  # noqa: N815
        self.remoteTag: str | None = None  # noqa: N815
        self.localSequenceNumber = 0  # noqa: N815
        self.remoteSequenceNumber = 0  # noqa: N815
        self.localParty: Address | None = None  # noqa: N815
        self.remoteParty: Address | None = None  # noqa: N815
        self.remoteTarget: SipURI | None = None  # noqa: N815
        self.localContact: Address | None = None  # noqa: N815
        self.provider = None
        self.state = None

    def getCallId(self) -> CallIdHeader:  # noqa: N802
        return CallIdHeader(self.callId)

    def setLocalSequenceNumber(self, number: int) -> None:  # noqa: N802
        self.localSequenceNumber = number

    def getLocalSequenceNumber(self) -> int:  # noqa: N802
        return self.localSequenceNumber

    def getLocalTag(self) -> str | None:  # noqa: N802
        return self.localTag

    def getRemoteTag(self) -> str | None:  # noqa: N802
        return self.remoteTag

    def createRequest(self, method: str) -> Request:  # noqa: N802
        factory = SipFactory.getInstance()
        headers = factory.createHeaderFactory()
        self.localSequenceNumber += 1
        via = headers.createViaHeader(
            self.provider.ip if self.provider else "127.0.0.1",
            self.provider.port if self.provider else 5060,
            "UDP",
            SipFactory.newBranch(),
        )
        via.setRPort()
        request = factory.createMessageFactory().createRequest(
            self.remoteTarget,
            method,
            CallIdHeader(self.callId),
            headers.createCSeqHeader(self.localSequenceNumber, method),
            FromHeader(self.localParty, self.localTag),
            ToHeader(self.remoteParty, self.remoteTag),
            [via],
            headers.createMaxForwardsHeader(70),
        )
        if self.localContact is not None:
            request.addHeader(headers.createContactHeader(self.localContact))
        return request

    def createAck(self, cseq: int) -> Request:  # noqa: N802
        """Dialog.createAck: an ACK for the INVITE's sequence number, its request line the
        remote target, no new local sequence number."""
        factory = SipFactory.getInstance()
        headers = factory.createHeaderFactory()
        via = headers.createViaHeader(
            self.provider.ip if self.provider else "127.0.0.1",
            self.provider.port if self.provider else 5060,
            "UDP",
            SipFactory.newBranch(),
        )
        via.setRPort()
        return factory.createMessageFactory().createRequest(
            self.remoteTarget,
            Request.ACK,
            CallIdHeader(self.callId),
            headers.createCSeqHeader(cseq, Request.ACK),
            FromHeader(self.localParty, self.localTag),
            ToHeader(self.remoteParty, self.remoteTag),
            [via],
            headers.createMaxForwardsHeader(70),
        )

    def sendAck(self, request: Request) -> None:  # noqa: N802
        from fastbee.app.sip.server import sip_layer  # noqa: PLC0415

        sip_layer.udpSipServer().sendRequest(request, _uri_target(request.getRequestURI()))

    def sendRequest(self, client_transaction: "ClientTransaction") -> None:  # noqa: N802
        """Dialog.sendRequest: the request goes out inside the dialog — the transaction carries
        the dialog so its response finds it."""
        client_transaction.dialog = self
        client_transaction.sendRequest()

    def delete(self) -> None:  # noqa: N802
        self.state = "TERMINATED"


class ClientTransaction:
    """The transaction the provider keeps: its request, its dialog; ``sendRequest`` hands the
    request to the provider (the port's stack sends it over UDP and matches the response)."""

    def __init__(self, request: Request, call_id: str | None) -> None:
        self.request = request
        self.dialog = Dialog(call_id) if call_id is not None else None
        self.branch: str | None = None
        self.peer: tuple[str, int] | None = None
        self.state = "INITIALIZED"
        self.response: Response | None = None
        self.done = threading.Event()

    def sendRequest(self) -> None:  # noqa: N802
        from fastbee.app.sip.server import sip_layer  # noqa: PLC0415

        sip_layer.udpSipServer().sendRequest(self.request, None, self)

    def getResponse(self) -> Response | None:  # noqa: N802
        return self.response

    def getDialog(self) -> Dialog | None:  # noqa: N802
        return self.dialog

    def getRequest(self) -> Request:  # noqa: N802
        return self.request

    def terminate(self) -> None:  # noqa: N802
        self.state = "TERMINATED"
        self.done.set()


class ServerTransaction:
    """SIPServerTransaction: the request it was created for, where it came from, and the
    responses sent on it (the stack resends the last one to a retransmitted request)."""

    def __init__(self, request: Request, peer: tuple[str, int] | None = None) -> None:
        self.request = request
        request.peer = peer
        self.peer = peer
        self.last_response: bytes | None = None
        self.dialog: Dialog | None = None
        self.state = "INITIALIZED"

    def getRequest(self) -> Request:  # noqa: N802
        return self.request

    def getDialog(self) -> Dialog | None:  # noqa: N802
        return self.dialog

    def getPeerAddress(self):  # noqa: N802
        return self.peer

    def sendResponse(self, response: Response) -> None:  # noqa: N802
        """SIPServerTransactionImpl.sendResponse: a 2xx to an INVITE must carry a Contact
        header (the check throws before anything is sent)."""
        from fastbee.app.sip.server import sip_layer  # noqa: PLC0415

        if (
            self.request.getMethod() == Request.INVITE
            and 200 <= response.getStatusCode() < 300
            and response.getHeader("Contact") is None
        ):
            raise SipException("Contact Header is mandatory for the OK to the INVITE")
        sip_layer.udpSipServer().sendResponse(response, self)


class RequestEvent:
    def __init__(self, request: Request, server_transaction: ServerTransaction | None, peer) -> None:
        self.request = request
        self.serverTransaction = server_transaction  # noqa: N815
        self.peer = peer

    def getRequest(self) -> Request:  # noqa: N802
        return self.request

    def getServerTransaction(self) -> ServerTransaction | None:  # noqa: N802
        return self.serverTransaction

    def getPeerAddress(self):  # noqa: N802
        return self.peer


class ResponseEvent:
    def __init__(self, response: Response, client_transaction: ClientTransaction | None, dialog: Dialog | None) -> None:
        self.response = response
        self.clientTransaction = client_transaction  # noqa: N815
        self.dialog = dialog

    def getResponse(self) -> Response:  # noqa: N802
        return self.response

    def getClientTransaction(self) -> ClientTransaction | None:  # noqa: N802
        return self.clientTransaction

    def getDialog(self) -> Dialog | None:  # noqa: N802
        return self.dialog


class TimeoutEvent:
    def __init__(self, client_transaction=None, server_transaction=None, timeout=0) -> None:
        self.clientTransaction = client_transaction  # noqa: N815
        self.serverTransaction = server_transaction  # noqa: N815


class SipFactory:
    """SipFactory.getInstance(): the address, header and message factories behind it."""

    _instance: "SipFactory | None" = None

    def __init__(self) -> None:
        self.pathName: str | None = None  # noqa: N815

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

    @staticmethod
    def newBranch() -> str:
        """gov.nist.javax.sip.Utils.generateBranchId: the magic cookie, the stack's signature
        (the hex of a 0..999 number's decimal text, drawn once per run), a dash and the MD5 of
        the decimal text of a long built from a random number, a counter and two clocks."""
        global _branch_signature, _branch_counter
        if _branch_signature is None:
            _branch_signature = str(random.randint(0, 999)).encode().hex()
        value = random.getrandbits(64) + _branch_counter + int(time.time() * 1000) + time.time_ns()
        value = (value + 2**63) % 2**64 - 2**63  # a Java long's wrap
        _branch_counter += 1
        digest = hashlib.md5(str(value).encode()).hexdigest()
        return f"z9hG4bK-{_branch_signature}-{digest}"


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

    def createWWWAuthenticateHeader(self, scheme: str = "Digest") -> WWWAuthenticateHeader:  # noqa: N802
        return WWWAuthenticateHeader(scheme)

    def createDateHeader(self, date: str) -> DateHeader:  # noqa: N802
        return DateHeader(date)

    def getNewCallId(self) -> CallIdHeader:  # noqa: N802
        from fastbee.app.sip.server import sip_layer

        return sip_layer.udpSipServer().getNewCallId()


def _new_call_id() -> str:
    """What a live SipProvider's getNewCallId generates: a random id of this stack, at its
    own address (the disabled provider has no address to name)."""
    return uuid.uuid4().hex + "@127.0.0.1"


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

    def createResponse(self, status_code: int, request: Request) -> Response:
        """MessageFactoryImpl.createResponse(int, Request): the response to a request, carrying
        the request's routing headers in jain-sip's order and the reason phrase of the code."""
        response = Response()
        response.statusCode = status_code
        response.reasonPhrase = REASON_PHRASES.get(status_code, "Unknown Status")
        response.request = request
        for name in _RESPONSE_COPIES:
            for header in request.getHeaders(name):
                response.addHeader(header)
        return response


def _uri_target(uri: SipURI | None) -> tuple[str, int] | None:
    """Where a request goes: its request URI's host and port (5060 without one)."""
    if uri is None:
        return None
    return uri.getHost(), uri.getPort()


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

    def sendRequest(self, request: Request, peer=None, transaction=None) -> None:  # noqa: N802
        pass

    def sendResponse(self, response, transaction=None) -> None:  # noqa: N802
        pass
