"""com.fastbee.sip.handler.req.ReqAbstractHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/ReqAbstractHandler.java):
what every request handler stands on — the server transaction of an event (found, or new), the
factories, the 200 answer (responseAck) and the request's content as an element."""

from __future__ import annotations

import logging
import sys
import time

from fastbee.app.sip.handler.i_req_handler import IReqHandler
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import (
    ParseException,
    Response,
    SipFactory,
    TransactionAlreadyExistsException,
    TransactionUnavailableException,
)
from fastbee.app.sip.util.dom4j_element import read_xml
from fastbee.web.errors import JavaError, stack_trace

log = logging.getLogger("com.fastbee.sip.handler.req.ReqAbstractHandler")

_ENTITIES = (b"&lt;", b"&gt;", b"&amp;", b"&apos;", b"&quot;")
XML_ERRORS = ("org.dom4j.DocumentException", "org.xml.sax.SAXException")


def is_xml_error(error: BaseException) -> bool:
    """Whether the error is the DocumentException or the SAXException a handler's catch lists."""
    return isinstance(error, JavaError) and error.java_class in XML_ERRORS


def print_stack_trace(error: BaseException) -> None:
    """e.printStackTrace(): the class line and the frames, on stderr."""
    print(stack_trace(error), file=sys.stderr)


class ReqAbstractHandler(IReqHandler):
    def __init__(self) -> None:
        self.udpSipServer = sip_layer.udpSipServer()  # @Qualifier("udpSipServer") SipProvider  # noqa: N815

    def getServerTransaction(self, evt):  # noqa: N802
        request = evt.getRequest()
        serverTransaction = evt.getServerTransaction()  # noqa: N815
        # 判断TCP还是UDP
        reqViaHeader = request.getHeader("Via")  # noqa: N815
        isTcp = reqViaHeader.getTransport() == "TCP"  # noqa: N815
        if serverTransaction is None and not isTcp:
            # SipStackImpl.findTransaction(request, true), else a new one
            provider = self.udpSipServer
            found = getattr(provider, "findServerTransaction", None)
            serverTransaction = found(request) if found is not None else None  # noqa: N815
            if serverTransaction is None:
                try:
                    serverTransaction = provider.getNewServerTransaction(request, evt.getPeerAddress())  # noqa: N815
                except (TransactionAlreadyExistsException, TransactionUnavailableException) as e:
                    print_stack_trace(e)  # an ACK has no server transaction: null is returned
        return serverTransaction

    def getHeaderFactory(self):  # noqa: N802
        return SipFactory.getInstance().createHeaderFactory()

    def getMessageFactory(self):  # noqa: N802
        return SipFactory.getInstance().createMessageFactory()

    def responseAck(self, evt_or_transaction, statusCode: int | None = None, msg: str | None = None) -> Response:  # noqa: N802
        """responseAck(evt): 200 to the event's request; responseAck(tx, code[, msg]): the answer
        on that transaction, a missing To tag filled with the time, the dialog deleted after a
        final answer to anything but NOTIFY."""
        if statusCode is None:
            response = self.getMessageFactory().createResponse(Response.OK, evt_or_transaction.getRequest())
            self.getServerTransaction(evt_or_transaction).sendResponse(response)
            return response
        serverTransaction = evt_or_transaction  # noqa: N815
        toHeader = serverTransaction.getRequest().getHeader("To")  # noqa: N815
        if toHeader.getTag() is None:
            toHeader.setTag(str(int(time.time() * 1000)))
        response = self.getMessageFactory().createResponse(statusCode, serverTransaction.getRequest())
        if msg is not None:
            response.setReasonPhrase(msg)
        serverTransaction.sendResponse(response)
        if statusCode >= 200 and "NOTIFY" != (serverTransaction.getRequest().getMethod() or "").upper():
            if serverTransaction.getDialog() is not None:
                serverTransaction.getDialog().delete()
        return response

    def getRootElement(self, evt, charset: str | None = "gb2312"):  # noqa: N802
        """The content as an element: an ampersand kept only where it opens one of the five
        entities (对海康出现的未转义字符做处理), read in the charset, doctype declarations
        disallowed.  None without content — the error line names the From header and the length."""
        if charset is None:
            charset = "gb2312"
        request = evt.getRequest()
        rawContent = request.getRawContent()  # noqa: N815
        if rawContent is None:
            fromHeader = request.getHeader("From")  # noqa: N815
            log.error("rawContent is null,from:%s length:%s", fromHeader, request.getContentLength())
            return None
        result = bytearray()
        index = 0
        while index < len(rawContent):
            byte = rawContent[index]
            if byte == 0x26:  # '&'
                if any(rawContent.startswith(entity, index) for entity in _ENTITIES):
                    result.append(byte)
            else:
                result.append(byte)
            index += 1
        return read_xml(bytes(result), charset)

    def XMLChars(self, s: str | None) -> str | None:  # noqa: N802
        """XMLChars: the control characters dropped (the caller's result is unused, as in Java)."""
        if s is None or s == "":
            return s
        import re

        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)


__all__ = ["ParseException", "ReqAbstractHandler", "is_xml_error", "print_stack_trace"]
