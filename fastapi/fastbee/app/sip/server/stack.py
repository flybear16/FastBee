"""gov.nist.javax.sip (jain-sip-ri 1.3.0-91): the slice of the NIST stack the backend runs on.

StringMsgParser turns a datagram into the Request or Response the handlers read; MessageEncoderImpl
is ``jain_sip.Message.encode``; UDPMessageProcessor is the one UDP listening point, a
DatagramProtocol on uvicorn's event loop; SIPTransactionStack keeps the server and the client
transactions — matched by the Via branch, the CSeq method and the call id — and their RFC 3261
timers over UDP (a request that got no answer is resent at 500 ms, doubling, for 32 s; the last
response of a server transaction is resent to a retransmitted request).  SipProviderImpl is
``UdpSipProvider``, the ``udpSipServer`` bean while ``sip.enabled`` is true.

Every packet's business runs on a worker thread: GBListenerImpl's processRequest and
processResponse are ``@Async("taskExecutor")``.  A send asked for from any thread hops back to the
event loop.  The listen port may differ from the configured ``sip.port`` the requests name
(``FASTBEE_SIP_LISTEN_PORT``, the oracle's listener holds the configured one on this machine)."""

from __future__ import annotations

import asyncio
import itertools
import logging
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastbee.app.sip.server.jain_sip import (
    CallIdHeader,
    ClientTransaction,
    GenericHeader,
    ParseException,
    Request,
    RequestEvent,
    Response,
    ResponseEvent,
    ServerTransaction,
    SipFactory,
    TimeoutEvent,
    TransactionUnavailableException,
    ViaHeader,
)
from fastbee.web.errors import JavaError, stack_trace

log = logging.getLogger("fastbee.nist")
_uncaught_logger = logging.getLogger("org.springframework.aop.interceptor.SimpleAsyncUncaughtExceptionHandler")
_SIGNATURES = {
    "processRequest": "public void com.fastbee.sip.server.impl.GBListenerImpl.processRequest(javax.sip.RequestEvent)",
    "processResponse": "public void com.fastbee.sip.server.impl.GBListenerImpl.processResponse(javax.sip.ResponseEvent)",
}

_task_executor: ThreadPoolExecutor | None = None
_thread_numbers = itertools.count(1)


def _name_thread() -> None:
    # ThreadPoolTaskConfig: the prefix "sip-", the threads numbered from 1 as Spring numbers them
    threading.current_thread().name = f"sip-{next(_thread_numbers)}"


def task_executor() -> ThreadPoolExecutor:
    """The "taskExecutor" bean: corePoolSize the processor count, a queue that never fills
    (10000 places), one thread per @Async call in practice."""
    global _task_executor
    if _task_executor is None:
        _task_executor = ThreadPoolExecutor(max_workers=os.cpu_count() or 1, initializer=_name_thread)
    return _task_executor


def shutdown_task_executor() -> None:
    """The executor stops with the application; a fresh one numbers its threads from 1 again."""
    global _task_executor
    if _task_executor is not None:
        _task_executor.shutdown(wait=False)
        _task_executor = None

T1 = 0.5  # RTT estimate
T2 = 4.0  # the maximum retransmission interval for non-INVITE
TIMER_B = 32.0  # INVITE: give up waiting
TIMER_F = 32.0  # non-INVITE: give up waiting
TIMER_J = 32.0  # 64*T1: a server transaction lives this long after its final response
TIMER_K = 32.0  # a client transaction lives this long after its final response
MAX_DATAGRAM = 65535


# ------------------------------------------------------------------ StringMsgParser


class StringMsgParser:
    """The parser of one SIP message as it arrives over UDP."""

    @staticmethod
    def parse(data: bytes, peer: tuple[str, int] | None = None) -> Request | Response:
        head, separator, rest = data.partition(b"\r\n\r\n")
        if not separator:
            head, separator, rest = data.partition(b"\n\n")
        lines = [line.decode("utf-8", "replace").rstrip("\r") for line in head.split(b"\n")]
        if not lines or not lines[0].strip():
            raise ParseException(None)
        message = StringMsgParser._start_line(lines[0].strip())
        message.peer = peer
        unfolded: list[str] = []
        for line in lines[1:]:
            if line[:1] in (" ", "\t") and unfolded:  # a folded header continues the one before
                unfolded[-1] += " " + line.strip()
            else:
                unfolded.append(line)
        for line in unfolded:
            if not line.strip():
                continue
            name, colon, value = line.partition(":")
            if not colon or not name.strip():
                raise ParseException(None)  # jain-sip refuses the message: the stack answers 400
            message.addHeader(GenericHeader(name.strip(), value.strip()))
        length = message.getHeader("Content-Length")
        try:
            count = int(length.value.split(";")[0]) if length is not None else 0
        except ValueError as error:
            raise ParseException(None) from error
        content = rest[:count] if separator else b""
        if content or count:
            message.content = content
        return message

    @staticmethod
    def _start_line(line: str) -> Request | Response:
        parts = line.split(" ", 2)
        if len(parts) == 3 and parts[0] == "SIP/2.0" and parts[1].isdigit() and len(parts[1]) == 3:
            response = Response()
            response.statusCode = int(parts[1])
            response.reasonPhrase = parts[2].strip() or None
            return response
        if len(parts) == 3 and parts[2] == "SIP/2.0" and parts[0].isupper() and parts[0].isalpha():
            from fastbee.app.sip.server.jain_sip import SipURI

            request = Request()
            request.method = parts[0]
            try:
                request.requestLine = SipURI.parse(parts[1])
            except ValueError as error:
                raise ParseException(None) from error
            return request
        raise ParseException(None)


# ------------------------------------------------------------------ UDPMessageProcessor


class _Protocol(asyncio.DatagramProtocol):
    def __init__(self, provider: "UdpSipProvider") -> None:
        self.provider = provider

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.provider.received(data, addr)

    def error_received(self, error: Exception) -> None:  # noqa: N802
        log.warning("UDP message processor error: %s", error)


# ------------------------------------------------------------------ SipProviderImpl


class UdpSipProvider:
    """SipProviderImpl over one UDP ListeningPoint."""

    def __init__(self, ip: str, port: int, listen_port: int | None = None) -> None:
        self.ip = ip  # the address the requests name and the call ids carry
        self.port = port  # the port the requests name (sip.port)
        self.listen_ip = ip  # noqa: N815  # the bind
        self.listen_port = port if listen_port is None else listen_port  # noqa: N815  # 0: ephemeral
        self.listener: Any = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.transport: asyncio.DatagramTransport | None = None
        self.lock = threading.RLock()
        self.server_transactions: dict[tuple, ServerTransaction] = {}
        self.client_transactions: dict[tuple, ClientTransaction] = {}
        self.dialogs: dict[tuple, Any] = {}
        self.timers: set[object] = set()

    # the bean's API
    def addSipListener(self, listener) -> None:  # noqa: N802
        self.listener = listener

    def removeSipListener(self, listener) -> None:  # noqa: N802
        if self.listener is listener:
            self.listener = None

    def getNewCallId(self) -> CallIdHeader:  # noqa: N802
        return CallIdHeader(f"{uuid.uuid4().hex}@{self.ip}")

    def getNewServerTransaction(self, request: Request, peer=None) -> ServerTransaction:  # noqa: N802
        """SipProviderImpl.getNewServerTransaction: an ACK has no server transaction ("Cannot
        create Server transaction for ACK"), any other request the one of its transaction."""
        if request.getMethod() == Request.ACK:
            raise TransactionUnavailableException("Cannot create Server transaction for ACK")
        key = transaction_key(request)
        with self.lock:
            found = self.server_transactions.get(key)
            if found is not None:
                return found
            transaction = ServerTransaction(request, peer if peer is not None else request.peer)
            self.server_transactions[key] = transaction
            return transaction

    def findServerTransaction(self, request: Request) -> ServerTransaction | None:
        return self.server_transactions.get(transaction_key(request))

    def getNewClientTransaction(self, request: Request) -> ClientTransaction:  # noqa: N802
        via = request.getHeader("Via")
        if via is not None and (via.getBranch() is None or not via.getBranch().startswith("z9hG4bK")):
            via.setBranch(SipFactory.newBranch())  # SIPProviderImpl: a branch that is not RFC 3261's
        call_id = request.getHeader("Call-ID")
        transaction = ClientTransaction(request, call_id.getCallId() if call_id is not None else None)
        transaction.branch = via.getBranch() if via is not None else None
        transaction.peer = _target_of(request.getRequestURI())
        transaction.provider = self
        with self.lock:
            self.client_transactions[client_key(request)] = transaction
        return transaction

    def getNewDialog(self, transaction: ClientTransaction) -> Any | None:  # noqa: N802
        return transaction.dialog

    # sends: any thread
    def sendRequest(self, request: Request, peer=None, transaction: ClientTransaction | None = None) -> None:  # noqa: N802
        target = peer
        if target is None and transaction is not None:
            target = transaction.peer
        if target is None:
            target = _target_of(request.getRequestURI())
        self._send(request.encode(), target)
        if transaction is not None:
            transaction.state = "TRYING"
            self._start_retransmissions(transaction)

    def sendResponse(self, response: Response, transaction: ServerTransaction | None = None) -> None:  # noqa: N802
        data = response.encode()
        target = transaction.peer if transaction is not None else response.peer
        if transaction is not None:
            via = transaction.request.getHeader("Via")
            target = _reply_address(via, transaction.peer)
            transaction.last_response = data
            transaction.state = "COMPLETED"
            self._later(TIMER_J, self._forget_server, transaction_key(transaction.request))
        self._send(data, target)

    # the listening point, on the event loop
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.transport, _ = await self.loop.create_datagram_endpoint(
            lambda: _Protocol(self), local_addr=(self.listen_ip, self.listen_port)
        )
        log.info("startUdpListener")
        log.info("Sip Server UDP 启动成功 port %s", self.port)

    async def stop(self) -> None:
        if self.transport is not None:
            self.transport.close()
            self.transport = None
        shutdown_task_executor()

    def received(self, data: bytes, addr: tuple[str, int]) -> None:
        if len(data) > MAX_DATAGRAM:
            return
        try:
            message = StringMsgParser.parse(data, addr)
        except ParseException:
            log.error("Parsing error: the message from %s is not SIP", addr)
            self._send(b"SIP/2.0 400 Bad Request\r\nContent-Length: 0\r\n\r\n", addr)
            return
        if isinstance(message, Request):
            self._request_arrived(message, addr)
        else:
            self._response_arrived(message, addr)

    def _request_arrived(self, request: Request, addr: tuple[str, int]) -> None:
        """What the NIST stack does when a request arrives: the Via is filled from the source;
        an ACK matches no transaction and goes to the listener as it is; a BYE or CANCEL outside
        any dialog is answered 481 by the dialog filter; an INVITE's server transaction answers
        100 Trying first; the request then goes to the listener on a worker thread."""
        via = request.getHeader("Via")
        fill_via(via, addr)
        method = request.getMethod()
        if method == Request.ACK:
            self._dispatch(lambda: self._listener_call("processRequest", RequestEvent(request, None, addr)))
            return
        key = transaction_key(request)
        with self.lock:
            existing = self.server_transactions.get(key)
            if existing is not None:
                if existing.last_response is not None:
                    self._send(existing.last_response, _reply_address(via, addr))
                return  # a retransmission is not dispatched twice
            existing = ServerTransaction(request, addr)
            self.server_transactions[key] = existing
        self._later(TIMER_J, self._forget_server, key)
        if method in (Request.BYE, Request.CANCEL) and not self._dialog_of(request):
            response = SipFactory.getInstance().createMessageFactory().createResponse(481, request)
            existing.last_response = response.encode()
            self._send(existing.last_response, _reply_address(via, addr))
            return  # DialogFilter.sendCallOrTransactionDoesNotExistResponse: the listener hears nothing
        if method == Request.NOTIFY and not self._dialog_of(request):
            # DialogFilter: automatic dialog support, a NOTIFY with no subscription is 481
            response = SipFactory.getInstance().createMessageFactory().createResponse(481, request)
            response.setReasonPhrase("Subscription does not exist")
            existing.last_response = response.encode()
            self._send(existing.last_response, _reply_address(via, addr))
            return
        if method == Request.INVITE:  # DialogFilter.sendTryingResponse
            trying = SipFactory.getInstance().createMessageFactory().createResponse(Response.TRYING, request)
            existing.last_response = trying.encode()
            self._send(existing.last_response, _reply_address(via, addr))
        self._dispatch(lambda: self._listener_call("processRequest", RequestEvent(request, existing, addr)))

    def _dialog_of(self, request: Request):  # noqa: N802
        call_id, from_header, to_header = request.getHeader("Call-ID"), request.getHeader("From"), request.getHeader("To")
        if call_id is None or from_header is None or to_header is None:
            return None
        return self.dialogs.get((call_id.getCallId(), from_header.getTag(), to_header.getTag()))

    def _response_arrived(self, response: Response, addr: tuple[str, int]) -> None:
        with self.lock:
            transaction = self.client_transactions.get(client_key(response))
            if transaction is None:
                log.info("response：,%s, no transaction for it", response.reasonPhrase)
                return
            transaction.response = response
            if response.getStatusCode() < 300 and transaction.request.getMethod() == "INVITE":
                _confirm_dialog(transaction, response)  # the stack's dialog for a 2xx to INVITE
            final = response.getStatusCode() >= 200
            if final:
                transaction.state = "TERMINATED"
                self._stop_retransmissions(transaction)
                self._later(TIMER_K, self._forget_client, client_key(response))
            transaction.done.set()
        self._dispatch(
            lambda: self._listener_call("processResponse", ResponseEvent(response, transaction, transaction.dialog))
        )

    def _listener_call(self, method: str, event) -> None:
        listener = self.listener
        if listener is None:
            return
        try:
            getattr(listener, method)(event)
        except Exception as error:  # SimpleAsyncUncaughtExceptionHandler.handleUncaughtException
            trace = stack_trace(error)
            head, _, frames = trace.partition("\n")
            if ": " not in head:  # logback prints the throwable's first line as "Class: null"
                head += ": null"
            trace = head + ("\n" + frames if frames else "")
            if not isinstance(error, JavaError):  # the port's own error behind the Java class
                trace += f"\n\t({type(error).__name__}: {error})"
            _uncaught_logger.error(
                "Unexpected exception occurred invoking async method: %s\n%s",
                _SIGNATURES.get(method, method),
                trace,
            )

    def _dispatch(self, call) -> None:
        """@Async("taskExecutor"): the listener's method runs on a sip-N worker thread."""

        async def run() -> None:
            try:
                await self.loop.run_in_executor(task_executor(), call)
            except RuntimeError:  # the loop closed under us at shutdown
                pass

        if self.loop is not None:
            self.loop.create_task(run())

    def _send(self, data: bytes, target: tuple[str, int]) -> None:
        if self.transport is None or target is None:
            return
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.transport.sendto, data, target)

    def _later(self, seconds: float, call, *args) -> None:
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._call_later, seconds, call, *args)

    def _call_later(self, seconds: float, call, *args) -> None:
        self.timers.add(self.loop.call_later(seconds, call, *args))

    def _forget_server(self, key) -> None:
        with self.lock:
            self.server_transactions.pop(key, None)

    def _forget_client(self, key) -> None:
        with self.lock:
            self.client_transactions.pop(key, None)

    # RFC 3261 §17.1.1.2 over UDP
    def _start_retransmissions(self, transaction: ClientTransaction) -> None:
        transaction.retransmit_interval = T1
        transaction.retransmit_handle = None
        self._later(T1, self._retransmit, transaction, T1)
        self._later(TIMER_B if transaction.request.getMethod() == "INVITE" else TIMER_F, self._timeout, transaction)

    def _retransmit(self, transaction: ClientTransaction, interval: float) -> None:
        """Timer A / Timer E: the request again, the interval doubling (to T2 for a non-INVITE),
        until the final answer (any answer, for an INVITE) ends it."""
        invite = transaction.request.getMethod() == "INVITE"
        with self.lock:
            if transaction.done.is_set() or transaction.state == "TERMINATED":
                return
            if invite and transaction.response is not None:
                return
            self._send(transaction.request.encode(), transaction.peer)
            nxt = interval * 2 if invite else min(interval * 2, T2)
        self._later(nxt, self._retransmit, transaction, nxt)

    def _stop_retransmissions(self, transaction: ClientTransaction) -> None:
        transaction.done.set()

    def _timeout(self, transaction: ClientTransaction) -> None:
        if transaction.response is None and not transaction.done.is_set():
            transaction.done.set()
            self._dispatch(lambda: self._listener_call("processTimeout", TimeoutEvent(transaction)))


def _confirm_dialog(transaction: ClientTransaction, response: Response) -> None:
    """SIPClientTransaction on a 2xx for INVITE: the dialog is confirmed — the local side from
    the request's From and Contact, the remote from the response's To tag and Contact."""
    from fastbee.app.sip.server.jain_sip import Dialog

    request = transaction.request
    call_id = request.getHeader("Call-ID")
    dialog = transaction.dialog if transaction.dialog is not None else Dialog(call_id.getCallId() if call_id else None)
    from_header, to_header = request.getHeader("From"), response.getHeader("To")
    local_contact, remote_contact = request.getHeader("Contact"), response.getHeader("Contact")
    if from_header is not None:
        dialog.localParty, dialog.localTag = from_header.getAddress(), from_header.getTag()
    if to_header is not None:
        dialog.remoteParty, dialog.remoteTag = to_header.getAddress(), to_header.getTag()
    if remote_contact is not None:
        dialog.remoteTarget = remote_contact.getAddress().getURI()
    elif to_header is not None:
        dialog.remoteTarget = to_header.getAddress().getURI()
    if local_contact is not None:
        dialog.localContact = local_contact.getAddress()
    dialog.provider = transaction_provider(transaction)
    dialog.state = "CONFIRMED"
    transaction.dialog = dialog


def transaction_provider(transaction: ClientTransaction):
    return getattr(transaction, "provider", None)


def transaction_key(request: Request) -> tuple:
    via = request.getHeader("Via")
    cseq = request.getHeader("CSeq")
    branch = via.getBranch() if via is not None else None
    method = cseq.getMethod() if cseq is not None else request.getMethod()
    if branch is not None and branch.startswith("z9hG4bK"):
        return (branch, method)
    from_header, call_id = request.getHeader("From"), request.getHeader("Call-ID")
    return (  # RFC 2543 transactions: the whole request identifies them
        call_id.getCallId() if call_id is not None else None,
        cseq.seq if cseq is not None else None,
        from_header.getTag() if from_header is not None else None,
        f"{via.host}:{via.port}" if via is not None else None,
        method,
    )


def client_key(message: Request | Response) -> tuple:
    """What a response carries to find its client transaction: the Via branch and the CSeq
    method (RFC 3261 §17.1.3)."""
    via = message.getHeader("Via")
    cseq = message.getHeader("CSeq")
    return (via.getBranch() if via is not None else None, cseq.getMethod() if cseq is not None else None)


def _target_of(uri) -> tuple[str, int] | None:
    if uri is None or not uri.host:
        return None
    host, _, port = str(uri.host).rpartition(":")
    if not host:
        host, port = str(uri.host), ""
    return host, int(port) if port.isdigit() else 5060


def fill_via(via: ViaHeader | None, addr: tuple[str, int]) -> None:
    """RFC 3581 as the stack fills the Via of an arrived request: rport takes the source port
    and received the source address; without rport, a sent-by of another address gets a received."""
    if via is None:
        return
    if via.rport_flag:
        via.setRPortValue(addr[1])
        via.setReceived(addr[0])
    elif via.received is None and via.host != addr[0]:
        via.setReceived(addr[0])


def _reply_address(via: ViaHeader | None, source: tuple[str, int] | None) -> tuple[str, int] | None:
    """Where a response goes (RFC 3581): rport and received name the packet's source; received
    alone the address with the Via port; else the sent-by."""
    if via is None:
        return source
    if via.rport_flag and via.received is not None:
        return via.received, via.rport if via.rport != -1 else (source[1] if source else 5060)
    if via.rport_flag:
        return source
    if via.received is not None:
        return via.received, via.getPort()
    return via.host, via.getPort()
