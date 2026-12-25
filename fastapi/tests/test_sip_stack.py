"""Unit R4: the SIP signaling — the wire codec (the forms the oracle sends, captured from it),
the digest check, the Via the stack fills, the stack over UDP (a transaction, the
retransmission of an unanswered request), the message body read into a bean, and the handlers
against fake services: REGISTER, MESSAGE (404 / 400 / 415 / dispatch), Keepalive, DeviceInfo,
Catalog, Alarm."""

from __future__ import annotations

import asyncio
import re
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import gb_device  # noqa: E402
from gb_device import FakeDevice  # noqa: E402

from fastbee.app.sip.domain.sip_device import SipDevice
from fastbee.app.sip.handler import wiring
from fastbee.app.sip.server import sip_layer, stack
from fastbee.app.sip.server.impl.gb_listener_impl import GBListenerImpl
from fastbee.app.sip.server.jain_sip import (
    CallIdHeader,
    ClientTransaction,
    Request,
    RequestEvent,
    Response,
    ServerTransaction,
    SipException,
    SipFactory,
    TransactionUnavailableException,
)
from fastbee.app.sip.util.digest_auth_util import DigestAuthUtil
from fastbee.web import container
from fastbee.web.errors import JavaError, NullPointerException

DEVICE = "34020000001320000001"
PEER = ("127.0.0.1", 40664)

# what a device sends, and the oracle's answers to it (the nonce is drawn per answer)
REGISTER = (
    "REGISTER sip:34020000002000000001@3402000000 SIP/2.0\n"
    "Via: SIP/2.0/UDP 127.0.0.1:40664;rport;branch=z9hG4bK903424917\n"
    f"From: <sip:{DEVICE}@3402000000>;tag=1139234\n"
    f"To: <sip:{DEVICE}@3402000000>\n"
    "Call-ID: 524024047\n"
    "CSeq: 1 REGISTER\n"
    f"Contact: <sip:{DEVICE}@127.0.0.1:40664>\n"
    "Max-Forwards: 70\n"
    "Expires: 3600\n"
    "Content-Length: 0\n"
)
ORACLE_401 = (
    "SIP/2.0 401 Unauthorized\r\n"
    "CSeq: 1 REGISTER\r\n"
    "Call-ID: 524024047\r\n"
    f"From: <sip:{DEVICE}@3402000000>;tag=1139234\r\n"
    f"To: <sip:{DEVICE}@3402000000>\r\n"
    "Via: SIP/2.0/UDP 127.0.0.1:40664;rport=40664;branch=z9hG4bK903424917;received=127.0.0.1\r\n"
    'WWW-Authenticate: Digest realm="3402000000",nonce="N",opaque="",stale=FALSE,algorithm=MD5\r\n'
    "Content-Length: 0\r\n\r\n"
)


def parse(text: str, peer=PEER) -> Request:
    """A datagram as the stack reads it (the texts here are written with LF for readability)."""
    return stack.StringMsgParser.parse(text.replace("\n", "\r\n").encode("gb2312"), peer)


def mask_nonce(text: str) -> str:
    return re.sub(r'nonce="[0-9a-f]{32}"', 'nonce="N"', text)


# ------------------------------------------------------------------ the codec


@pytest.fixture
def live(monkeypatch) -> stack.UdpSipProvider:
    """A UdpSipProvider as the layer's udpSipServer (started by the tests that send on it)."""
    provider = stack.UdpSipProvider("127.0.0.1", 5061, 0)
    monkeypatch.setattr(sip_layer, "_udp_sip_server", provider)
    return provider


def test_the_401_challenge_is_the_oracle_s_answer(live):
    provider = live
    request = parse(REGISTER)
    provider._request_arrived(request, PEER)
    transaction = provider.findServerTransaction(request)
    factory = SipFactory.getInstance()
    response = factory.createMessageFactory().createResponse(Response.UNAUTHORIZED, request)
    DigestAuthUtil().generateChallenge(factory.createHeaderFactory(), response, "3402000000")
    transaction.sendResponse(response)
    assert mask_nonce(transaction.last_response.decode("gb2312")) == ORACLE_401
    assert re.fullmatch(r"[0-9a-f]{32}", response.getHeader("WWW-Authenticate").getParameter("nonce"))
    assert response.getHeader("To").getTag() is None  # a REGISTER's answer carries no To tag


def test_the_200_of_a_registration_carries_date_contact_and_expires():
    request = parse(REGISTER)
    response = SipFactory.getInstance().createMessageFactory().createResponse(Response.OK, request)
    response.addHeader(SipFactory.getInstance().createHeaderFactory().createDateHeader("2026-12-25T16:23:59.022"))
    response.addHeader(request.getHeader("Contact"))
    response.addHeader(request.getHeader("Expires"))
    assert response.encode().decode() == (
        "SIP/2.0 200 OK\r\n"
        "CSeq: 1 REGISTER\r\n"
        "Call-ID: 524024047\r\n"
        f"From: <sip:{DEVICE}@3402000000>;tag=1139234\r\n"
        f"To: <sip:{DEVICE}@3402000000>\r\n"
        "Via: SIP/2.0/UDP 127.0.0.1:40664;rport;branch=z9hG4bK903424917\r\n"
        "Date: 2026-12-25T16:23:59.022\r\n"
        f"Contact: <sip:{DEVICE}@127.0.0.1:40664>\r\n"
        "Expires: 3600\r\n"
        "Content-Length: 0\r\n\r\n"
    )


@pytest.mark.parametrize(
    "wire, source_port, expected",
    [
        # no rport and the sent-by is the source: nothing is added
        ("SIP/2.0/UDP 127.0.0.1:37477;branch=z9hG4bK1", 37477, "SIP/2.0/UDP 127.0.0.1:37477;branch=z9hG4bK1"),
        # no rport, sent by another address: received is appended
        ("SIP/2.0/UDP 10.0.0.1:37792;branch=z9hG4bK2", 37792, "SIP/2.0/UDP 10.0.0.1:37792;branch=z9hG4bK2;received=127.0.0.1"),
        ("SIP/2.0/UDP 127.0.0.1:48427;rport=1;branch=z9hG4bK3", 48427, "SIP/2.0/UDP 127.0.0.1:48427;rport=48427;branch=z9hG4bK3;received=127.0.0.1"),
        # a received the device wrote is replaced in place
        (
            "SIP/2.0/UDP 127.0.0.1:43848;rport;received=10.9.9.9;branch=z9hG4bK4;ttl=5",
            43848,
            "SIP/2.0/UDP 127.0.0.1:43848;rport=43848;received=127.0.0.1;branch=z9hG4bK4;ttl=5",
        ),
        ("SIP/2.0/UDP 127.0.0.1:59714;branch=z9hG4bK5;rport", 59714, "SIP/2.0/UDP 127.0.0.1:59714;branch=z9hG4bK5;rport=59714;received=127.0.0.1"),
        ("SIP/2.0/UDP 127.0.0.1;rport;branch=z9hG4bK6", 41560, "SIP/2.0/UDP 127.0.0.1;rport=41560;branch=z9hG4bK6;received=127.0.0.1"),
    ],
)
def test_the_via_of_a_request_takes_rport_and_received_as_the_oracle_s_stack_fills_it(live, wire, source_port, expected):
    """Six REGISTERs sent to the oracle without credentials; the Via lines of its 401s."""
    provider = live
    request = parse(
        "REGISTER sip:x@y SIP/2.0\nVia: " + wire + "\nFrom: <sip:a@b>;tag=1\nTo: <sip:a@b>\nCall-ID: 1\nCSeq: 1 REGISTER\nContent-Length: 0\n"
    )
    provider._request_arrived(request, ("127.0.0.1", source_port))
    assert request.getHeader("Via").encode() == "Via: " + expected


def test_the_platform_s_own_via_puts_the_branch_before_rport():
    """RequestBuilderImpl: createViaHeader(…, branch) then setRPort() — the oracle's MESSAGE."""
    via = SipFactory.getInstance().createHeaderFactory().createViaHeader("127.0.0.1", 5061, "UDP", "z9hG4bK-1")
    via.setRPort()
    assert via.encode() == "Via: SIP/2.0/UDP 127.0.0.1:5061;branch=z9hG4bK-1;rport"


def test_a_branch_has_jain_sip_s_form():
    branches = [SipFactory.newBranch() for _ in range(50)]
    assert all(re.fullmatch(r"z9hG4bK-[0-9a-f]{2,6}-[0-9a-f]{32}", b) for b in branches)
    assert len(set(branches)) == 50
    assert len({branch.split("-")[1] for branch in branches}) == 1  # one signature per run


def test_a_gb2312_body_round_trips():
    device = FakeDevice(("127.0.0.1", 5062), DEVICE)
    text = device.respond(gb_device.CATALOG).replace("\r\n", "\n")
    request = parse(text)
    assert request.getMethod() == "MESSAGE"
    assert b"<CmdType>Catalog</CmdType>" in request.getRawContent()
    assert request.encode() == text.replace("\n", "\r\n").encode("gb2312")
    assert request.getHeader("Content-Type").encode() == "Content-Type: APPLICATION/MANSCDP+xml"
    device.close()


# ------------------------------------------------------------------ the digest check


def authorization(uri: str, response: str, **extra) -> str:
    params = f'username="Mufasa", realm="testrealm@host.com", nonce="dcd98b7102dd2f0e8b11d0f600bfb0c093", uri="{uri}", response="{response}"'
    for key, value in extra.items():
        params += f', {key}={value}'
    return f"Authorization: Digest {params}"


def digest_request(header: str, method: str = "REGISTER") -> Request:
    return parse(
        f"{method} sip:x@y SIP/2.0\nVia: SIP/2.0/UDP 127.0.0.1:1;branch=z9hG4bK1\nFrom: <sip:a@b>;tag=1\nTo: <sip:a@b>\n"
        f"Call-ID: 1\nCSeq: 1 {method}\n{header}\nContent-Length: 0\n"
    )


def test_the_rfc_2617_vector_passes_with_qop_auth():
    """RFC 2617 §3.9.1: Mufasa / Circle Of Life, GET /dir/index.html, nc 1, cnonce 0a4f113b."""
    request = digest_request(
        authorization("/dir/index.html", "6629fae49393a05397450978507c4ef1", nc="00000001", cnonce='"0a4f113b"', qop="auth", algorithm="MD5"),
        method="GET",
    )
    assert DigestAuthUtil().doAuthenticatePlainTextPassword(request, "Circle Of Life") is True
    assert DigestAuthUtil().doAuthenticatePlainTextPassword(request, "wrong") is False


def test_the_rfc_2069_form_passes_without_qop():
    request = digest_request(authorization("/dir/index.html", "670fd8c2df070c60b045671b8b24ff02"), method="GET")
    assert DigestAuthUtil().doAuthenticatePlainTextPassword(request, "Circle Of Life") is True


def test_the_device_s_digest_is_accepted_and_a_wrong_password_is_not():
    device = FakeDevice(("127.0.0.1", 5062), DEVICE)
    header = "Authorization: " + device._digest("REGISTER", "sip:34020000002000000001@3402000000", "a" * 32, "12345678")
    request = digest_request(header)
    assert DigestAuthUtil().doAuthenticatePlainTextPassword(request, "12345678") is True
    assert DigestAuthUtil().doAuthenticatePlainTextPassword(request, "123456789") is False


def test_a_credentials_header_without_realm_or_username_is_a_null_pointer():
    request = digest_request('Authorization: Digest username="Mufasa", response="x"')
    with pytest.raises(NullPointerException):
        DigestAuthUtil().doAuthenticatePlainTextPassword(request, "pw")
    with pytest.raises(NullPointerException):
        DigestAuthUtil().doAuthenticatePlainTextPassword(
            parse(REGISTER.replace("Content-Length: 0", 'Authorization: Digest realm="r"\nContent-Length: 0')), "pw"
        )


def test_the_nonce_is_32_hex_and_the_challenge_line_keeps_its_order():
    nonce = DigestAuthUtil().generateNonce()
    assert re.fullmatch(r"[0-9a-f]{32}", nonce)
    response = SipFactory.getInstance().createMessageFactory().createResponse(Response.UNAUTHORIZED, parse(REGISTER))
    DigestAuthUtil().generateChallenge(SipFactory.getInstance().createHeaderFactory(), response, "3402000000")
    assert mask_nonce(response.getHeader("WWW-Authenticate").encode()) == (
        'WWW-Authenticate: Digest realm="3402000000",nonce="N",opaque="",stale=FALSE,algorithm=MD5'
    )


# ------------------------------------------------------------------ the stack over UDP


class _AnsweringListener:
    """An IGBListener that answers 200 to what it is sent and counts the requests."""

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.responses: list[Response] = []
        self.arrived = threading.Event()

    def processRequest(self, evt) -> None:  # noqa: N802
        self.requests.append(evt.getRequest())
        factory = SipFactory.getInstance()
        evt.getServerTransaction().sendResponse(factory.createMessageFactory().createResponse(Response.OK, evt.getRequest()))
        self.arrived.set()

    def processResponse(self, evt) -> None:  # noqa: N802
        self.responses.append(evt.getResponse())
        self.arrived.set()

    def processTimeout(self, evt) -> None:  # noqa: N802
        pass


def _serve(provider, listener):
    """The provider (already the layer's) with that listener on an ephemeral port, and a bound
    "device" socket whose sends and receives go through the loop (never blocking it)."""

    class Running:
        port = 0
        sock = None

        async def __aenter__(self):
            self.provider = provider
            self.provider.addSipListener(listener)
            await self.provider.start()
            self.port = self.provider.transport.get_extra_info("sockname")[1]
            self.loop = asyncio.get_running_loop()
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("127.0.0.1", 0))
            self.sock.setblocking(False)
            return self

        async def send(self, text: str) -> None:
            await self.loop.sock_sendto(self.sock, text.replace("\n", "\r\n").encode("gb2312"), ("127.0.0.1", self.port))

        async def recv(self, timeout: float = 3.0) -> bytes:
            data, _ = await asyncio.wait_for(self.loop.sock_recvfrom(self.sock, 65535), timeout)
            return data

        async def __aexit__(self, *_):
            self.sock.close()
            await self.provider.stop()

    return Running()


async def _until(event: threading.Event, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while not event.is_set() and time.monotonic() < deadline:
        await asyncio.sleep(0.01)
    return event.is_set()


def test_a_request_over_udp_is_answered_and_an_unanswered_request_retransmits_after_half_a_second(live):
    listener = _AnsweringListener()

    async def run() -> tuple[bytes, bytes, bytes, float]:
        async with _serve(live, listener) as server:
            # the Via names the socket's own port, as a device's does
            await server.send(REGISTER.replace("40664", str(server.sock.getsockname()[1])))
            answer = await server.recv()  # the listener's 200, back over the socket
            assert await _until(listener.arrived)
            # a request of ours the "device" leaves unanswered: a copy comes after T1, 500 ms
            device = FakeDevice(("127.0.0.1", server.port), DEVICE)
            device.socket.setblocking(False)
            request = parse(
                "MESSAGE sip:34020000002000000001@127.0.0.1:5061 SIP/2.0\n"
                f"Via: SIP/2.0/UDP 127.0.0.1:{device.port};branch=z9hG4bK{device.port}\n"
                f"From: <sip:34020000002000000001@3402000000>;tag=1\n"
                f"To: <sip:{DEVICE}@3402000000>\n"
                "Call-ID: 1\n"
                "CSeq: 1 MESSAGE\n"
                "Max-Forwards: 70\n"
                "Content-Length: 0\n"
            )
            transaction = server.provider.getNewClientTransaction(request)
            transaction.peer = ("127.0.0.1", device.port)
            transaction.sendRequest()
            first, _ = await asyncio.wait_for(server.loop.sock_recvfrom(device.socket, 65535), 3)
            started = time.monotonic()
            second, _ = await asyncio.wait_for(server.loop.sock_recvfrom(device.socket, 65535), 3)
            gap = time.monotonic() - started
            # the device's 200 to it: the transaction ends and the listener hears the response
            lines = dict(
                re.findall(r"^(Via|From|To|Call-ID|CSeq): (.*)$", first.decode("gb2312", "replace"), re.M)
            )
            await server.loop.sock_sendto(
                device.socket,
                (
                    "SIP/2.0 200 OK\r\n"
                    + "\r\n".join(f"{name}: {lines[name]}" for name in ("Via", "From", "To", "Call-ID", "CSeq"))
                    + "\r\nContent-Length: 0\r\n\r\n"
                ).encode(),
                ("127.0.0.1", server.port),
            )
            for _ in range(300):
                if transaction.done.is_set() and len(listener.responses) == 1:
                    break
                await asyncio.sleep(0.01)
            assert transaction.done.is_set()
            device.close()
            return answer, first, second, gap

    answer, first, second, gap = asyncio.run(run())
    port = re.search(r"rport=(\d+)", answer.decode()).group(1)
    assert mask_nonce(answer.decode()).replace("200 OK", "401 Unauthorized") == ORACLE_401.replace("40664", port).replace(
        'WWW-Authenticate: Digest realm="3402000000",nonce="N",opaque="",stale=FALSE,algorithm=MD5\r\n', ""
    )
    assert second == first  # the retransmission is the same datagram
    assert 0.3 < gap < 1.0
    assert [r.getMethod() for r in listener.requests] == ["REGISTER"]
    assert [r.getStatusCode() for r in listener.responses] == [200]


def test_the_listener_runs_on_sip_numbered_threads(live):
    names: list[str] = []
    done = threading.Event()

    class Listener(_AnsweringListener):
        def processRequest(self, evt) -> None:  # noqa: N802
            names.append(threading.current_thread().name)
            evt.getServerTransaction().sendResponse(
                SipFactory.getInstance().createMessageFactory().createResponse(Response.OK, evt.getRequest())
            )
            done.set()

    async def run() -> None:
        async with _serve(live, Listener()) as server:
            await server.send(REGISTER)
            await server.recv()

    asyncio.run(run())
    assert done.wait(3)
    assert re.fullmatch(r"sip-\d+", names[0])


# ------------------------------------------------------------------ the handlers, on fake services


class _Services:
    """The services the handlers inject: records every call, holds the rows they read."""

    def __init__(self) -> None:
        self.devices: dict[str, SipDevice] = {}
        self.channels: dict[str, list] = {}
        self.iot: dict[str, SimpleNamespace] = {}
        self.configs: dict[str, SimpleNamespace] = {}
        self.calls: list[tuple] = []
        self.rows: list[tuple[str, object]] = []
        self.mqtt: list[tuple] = []

    # ISipDeviceService
    def selectSipDeviceBySipId(self, sipId):  # noqa: N803
        return self.devices.get(sipId)

    def exists(self, sipId):  # noqa: N803
        return sipId in self.devices  # noqa: SIM118  # the mapper's select ... is not None

    def updateDevice(self, device):  # noqa: N802
        self.calls.append(("updateDevice", device))
        self.devices[device.deviceSipId] = device
        return True

    def updateSipDeviceStatus(self, device):  # noqa: N802
        self.calls.append(("updateSipDeviceStatus", device))
        return 1

    # ISipDeviceChannelService
    def selectSipDeviceChannelByDeviceSipId(self, deviceSipId):  # noqa: N803
        return self.channels.get(deviceSipId, [])

    def updateChannel(self, deviceId, channel):  # noqa: N803
        self.rows.append((deviceId, channel))

    # IDeviceService
    def selectDeviceBySerialNumber(self, sn):  # noqa: N803
        return self.iot.get(sn)

    def insertDeviceAuto(self, deviceId, tenantId, productId):  # noqa: N803
        self.calls.append(("insertDeviceAuto", deviceId, tenantId, productId))
        return 1 if productId is not None else 0

    def updateDeviceStatusAndLocation(self, device, ip):  # noqa: N803
        self.calls.append(("updateDeviceStatusAndLocation", device.status, ip))

    # ISipConfigService
    def selectSipConfigBydeviceSipId(self, sipId):  # noqa: N803
        return self.configs.get(sipId)

    def syncSipConfig(self, config):  # noqa: N803
        self.calls.append(("syncSipConfig",))

    # IMqttService
    def publishInfo(self, device):  # noqa: N802
        self.mqtt.append(("info", device))

    def publishEvent(self, alarm):  # noqa: N802
        self.mqtt.append(("event", alarm))


class _Provider:
    """The udpSipServer of the handler tests: what is sent is kept, nothing goes on a socket."""

    def __init__(self) -> None:
        self.responses: list[tuple[int, str, object]] = []
        self.requests: list[Request] = []
        self.transactions: dict[tuple, ServerTransaction] = {}

    def addSipListener(self, listener) -> None:  # noqa: N802
        pass

    def getNewCallId(self):  # noqa: N802
        return CallIdHeader("1d2c3b4a5968778695a4b3c2d1e0f001@127.0.0.1")

    def getNewServerTransaction(self, request, peer=None):  # noqa: N802
        key = stack.transaction_key(request)
        self.transactions[key] = ServerTransaction(request, peer)
        return self.transactions[key]

    def findServerTransaction(self, request):  # noqa: N802
        return self.transactions.get(stack.transaction_key(request))

    def getNewClientTransaction(self, request):  # noqa: N802
        call_id = request.getHeader("Call-ID")
        transaction = ClientTransaction(request, call_id.getCallId() if call_id is not None else None)
        transaction.peer = ("127.0.0.1", 5060)
        transaction.provider = self
        return transaction

    def getNewDialog(self, transaction):  # noqa: N802
        return transaction.dialog

    def sendRequest(self, request, peer=None, transaction=None):  # noqa: N802
        self.requests.append(request)

    def sendResponse(self, response, transaction=None):  # noqa: N802
        self.responses.append((response.getStatusCode(), response.encode().decode("gb2312", "replace"), transaction))


@pytest.fixture
def sip(monkeypatch) -> SimpleNamespace:
    """The listener and every handler built over the fake provider and services."""
    provider, services = _Provider(), _Services()
    monkeypatch.setattr(sip_layer, "_udp_sip_server", provider)
    wiring.reset()
    container.register("com.fastbee.sip.server.IGBListener", GBListenerImpl())
    for name, service in (
        ("com.fastbee.sip.service.ISipDeviceService", services),
        ("com.fastbee.sip.service.ISipDeviceChannelService", services),
        ("com.fastbee.iot.service.IDeviceService", services),
        ("com.fastbee.sip.service.ISipConfigService", services),
        ("com.fastbee.sip.service.IMqttService", services),
    ):
        container.register(name, service)
    container.register("com.fastbee.sip.conf.SysSipConfig", SimpleNamespace(password="admin123456", domain="3402000000"))
    wiring.register()
    yield SimpleNamespace(provider=provider, services=services, listener=container.bean("com.fastbee.sip.server.IGBListener"))
    wiring.reset()


def message(body: str = "", peer=PEER) -> RequestEvent:
    """A MESSAGE from the device, as a handler's event: no transaction yet.  The texts are
    written with LF line ends; parse() makes them CRLF."""
    headers = (
        f"MESSAGE sip:34020000002000000001@3402000000 SIP/2.0\n"
        f"Via: SIP/2.0/UDP 127.0.0.1:{peer[1]};rport;branch=z9hG4bK1\n"
        f"From: <sip:{DEVICE}@3402000000>;tag=1\n"
        f"To: <sip:34020000002000000001@3402000000>\n"
        "Call-ID: 1\n"
        "CSeq: 1 MESSAGE\n"
        "Max-Forwards: 70\n"
    )
    if body:
        headers += "Content-Type: APPLICATION/MANSCDP+xml\n"
    length = len(body.replace("\n", "\r\n").encode("gb2312"))
    request = parse(headers + f"Content-Length: {length}\n" + ("\n" + body if body else ""), peer)
    return RequestEvent(request, None, peer)


def deliver(sip, evt) -> None:
    """What the stack hands the listener: the Via filled from where the datagram came."""
    stack.fill_via(evt.getRequest().getHeader("Via"), evt.getPeerAddress())
    sip.listener.processRequest(evt)


def status_lines(sip) -> list[str]:
    return [text.split("\r\n")[0] for _, text, _ in sip.provider.responses]


# ---- MESSAGE: the request processor


def test_a_message_from_a_device_without_a_row_is_answered_404(sip):
    deliver(sip, message())
    assert status_lines(sip) == ["SIP/2.0 404 device 34020000001320000001 not found"]
    assert ";tag=" in sip.provider.responses[0][1].split("To:")[1].split("\r\n")[0]  # responseAck gives To a tag


def test_a_message_without_a_body_is_400_content_is_null(sip):
    sip.services.devices[DEVICE] = SipDevice()
    deliver(sip, message())
    assert status_lines(sip) == ["SIP/2.0 400 content is null"]


def test_a_malformed_body_is_400_and_then_the_null_element(sip):
    sip.services.devices[DEVICE] = SipDevice()
    with pytest.raises(AttributeError):  # assert rootElement != null: off without -ea
        deliver(sip, message("<Notify><CmdType>Keepalive"))
    assert re.fullmatch(r"SIP/2.0 400 Error on line 1 of document .+ : .+", status_lines(sip)[0])


def test_a_root_element_without_a_handler_is_415(sip):
    sip.services.devices[DEVICE] = SipDevice()
    deliver(sip, message("<Control><CmdType>DeviceConfig</CmdType></Control>"))
    assert status_lines(sip) == ["SIP/2.0 415 Unsupported message type, must Control/Notify/Query/Response"]


def test_a_cmdtype_without_a_handler_is_dropped_without_an_answer(sip):
    sip.services.devices[DEVICE] = SipDevice()
    deliver(sip, message("<Notify><CmdType>MobilePosition</CmdType><DeviceID>1</DeviceID></Notify>"))
    deliver(sip, message("<Response><CmdType>DeviceControl</CmdType></Response>"))  # registered under "DeviceConfig"
    deliver(sip, message("<Response><CmdType>Nobody</CmdType></Response>"))
    assert status_lines(sip) == []


# ---- Notify: Keepalive and Alarm


def test_a_keepalive_updates_the_row_queries_the_catalog_and_is_answered_200(sip):
    device = SipDevice()
    device.deviceSipId, device.streamMode, device.transport = DEVICE, "UDP", "UDP"
    sip.services.devices[DEVICE] = device
    sip.services.configs[DEVICE] = config()
    deliver(sip, message(f"<Notify><CmdType>Keepalive</CmdType><SN>1</SN><DeviceID>{DEVICE}</DeviceID><Status>OK</Status></Notify>", ("127.0.0.1", 41000)))
    assert status_lines(sip) == ["SIP/2.0 200 OK"]
    assert (device.ip, device.port, device.hostAddress) == ("127.0.0.1", 41000, "127.0.0.1:41000")
    assert device.lastConnectTime is not None
    assert [name for name, *_ in sip.services.calls] == ["updateSipDeviceStatus"]
    assert [re.search(rb"<CmdType>(\w+)</CmdType>", r.getRawContent()).group(1) for r in sip.provider.requests] == [b"Catalog"]


def test_a_keepalive_for_an_id_without_a_row_gets_no_answer(sip):
    sip.services.devices[DEVICE] = SipDevice()
    deliver(sip, message("<Notify><CmdType>Keepalive</CmdType><SN>1</SN><DeviceID>nobody</DeviceID></Notify>"))
    assert status_lines(sip) == []
    assert sip.services.calls == []


def test_an_alarm_is_published_as_the_device_event_and_not_answered(sip):
    device = SipDevice()
    device.deviceSipId, device.deviceId = DEVICE, 19
    sip.services.devices[DEVICE] = device
    deliver(sip, message(gb_device.ALARM.format(sn=5088, device=DEVICE)))
    assert status_lines(sip) == []
    [(kind, alarm)] = sip.services.mqtt
    assert kind == "event"
    assert str(alarm) == (
        f"Alarm(deviceId={DEVICE}, alarmPriority=4, alarmTime=2026-12-25T16:00:00, alarmMethod=devAlarm, "
        "longitude=116.4074, latitude=39.9042, description=motion detected, info=com.fastbee.sip.server.msg.Alarm$Info@"
        + format(id(alarm.info) & 0xFFFFFFFF, "x")
        + ", sn=5088)"
    )
    assert alarm.alarmMethod == "devAlarm"
    assert alarm.info.alarmType == "1"


def test_an_alarm_method_the_enum_does_not_know_ends_the_read(sip):
    device = SipDevice()
    device.deviceSipId = DEVICE
    sip.services.devices[DEVICE] = device
    body = "<Notify><CmdType>Alarm</CmdType><SN>1</SN><DeviceID>x</DeviceID><AlarmMethod>9</AlarmMethod></Notify>"
    deliver(sip, message(body))
    assert sip.services.mqtt == []


# ---- Response: DeviceInfo and Catalog


def test_the_device_info_answer_fills_the_row_publishes_the_info_and_is_answered_200(sip):
    device = SipDevice()
    device.deviceSipId, device.streamMode = DEVICE, None
    sip.services.devices[DEVICE] = device
    deliver(sip, message("<Response><CmdType>DeviceInfo</CmdType><DeviceName>Cam</DeviceName><Manufacturer>Hikvision</Manufacturer><Model>IP Camera</Model><Firmware>V1.0</Firmware></Response>"))
    assert status_lines(sip) == ["SIP/2.0 200 OK"]
    assert (device.deviceName, device.manufacturer, device.model, device.firmware, device.streamMode) == ("Cam", "Hikvision", "IP Camera", "V1.0", "UDP")
    assert [name for name, *_ in sip.services.calls] == ["updateDevice"]
    assert [kind for kind, _ in sip.services.mqtt] == ["info"]


def test_the_catalog_answer_becomes_channel_rows(sip):
    device = SipDevice()
    device.deviceSipId = DEVICE
    sip.services.devices[DEVICE] = device
    body = gb_device.CATALOG.format(sn=1, device=DEVICE)
    body = body.replace("</DeviceList>", "<Item><DeviceID>34020000001110000001</DeviceID><Name>Business</Name></Item><Item><Name>No id</Name></Item><Item><DeviceID></DeviceID></Item><Item><DeviceID>440300</DeviceID><Name>Nanshan</Name></Item></DeviceList>")
    deliver(sip, message(body))
    assert status_lines(sip) == ["SIP/2.0 200 OK"]
    rows = {channel.channelSipId: channel for _, channel in sip.services.rows}
    assert [deviceId for deviceId, _ in sip.services.rows] == [DEVICE] * 4
    camera = rows["34020000001320000001"]
    assert (camera.channelName, camera.status, camera.hasaudio, camera.parental, camera.parentid) == ("Camera 01", 2, 0, 0, "34020000002000000001")
    assert (camera.port, str(camera.longitude), str(camera.latitude), camera.ptztype, camera.manufacture) == (30000, "116.4074", "39.9042", 1, "Hikvision")
    assert camera.registerTime is not None
    offline = rows["34020000001320000002"]
    assert (offline.status, offline.parental, offline.port, str(offline.longitude)) == (3, 1, 0, "0.00")
    assert offline.registerTime is not None
    business = rows["34020000001110000001"]
    assert (business.status, business.hasaudio, business.parental) == (3, 0, 1)  # type code 111: the default
    civil = rows["440300"]
    assert (civil.status, civil.parental, civil.civilcode, civil.hasaudio) == (1, 1, "4403", 0)
    assert (camera.civilcode, offline.civilcode) == ("3402000000", None)


def test_a_catalog_answer_without_a_device_list_is_not_answered(sip):
    sip.services.devices[DEVICE] = SipDevice()
    deliver(sip, message("<Response><CmdType>Catalog</CmdType><SN>1</SN><DeviceID>x</DeviceID></Response>"))
    assert status_lines(sip) == []
    assert sip.services.rows == []


def test_a_catalog_answer_with_a_number_that_does_not_parse_ends_the_handler(sip):
    sip.services.devices[DEVICE] = SipDevice()
    with pytest.raises(JavaError) as caught:
        deliver(sip, message("<Response><CmdType>Catalog</CmdType><DeviceList><Item><DeviceID>34020000001320000001</DeviceID><Port>abc</Port></Item></DeviceList></Response>"))
    assert caught.value.java_class == "java.lang.NumberFormatException"


# ---- REGISTER


def authorized(text: str = REGISTER, password: str = "12345678") -> str:
    """The REGISTER with the digest of the device's password."""
    digest = FakeDevice(("127.0.0.1", 5062), DEVICE)._digest(
        "REGISTER", "sip:34020000002000000001@3402000000", "0" * 32, password
    )
    return text.replace("Content-Length: 0", "Authorization: " + digest + "\nContent-Length: 0")


def config(password="12345678", productId=88):
    return SimpleNamespace(
        password=password, productId=productId, domain="3402000000", ip="127.0.0.1", port=5061,
        serverSipid="34020000002000000001",
    )


def test_a_register_without_credentials_is_the_401_challenge(sip):
    sip.services.configs[DEVICE] = config()
    deliver(sip, RequestEvent(parse(REGISTER), None, PEER))
    assert len(sip.provider.responses) == 1
    code, text, _ = sip.provider.responses[0]
    assert code == Response.UNAUTHORIZED
    assert mask_nonce(text) == ORACLE_401


def test_a_register_with_the_wrong_password_is_403_wrong_password(sip):
    sip.services.configs[DEVICE] = config()
    deliver(sip, RequestEvent(parse(authorized(password="wrong")), None, PEER))
    assert status_lines(sip) == ["SIP/2.0 403 wrong password"]


def test_a_register_of_a_device_whose_product_has_no_config_is_ignored(sip):
    deliver(sip, RequestEvent(parse(REGISTER), None, PEER))
    assert sip.provider.responses == []


def test_the_register_is_the_oracle_s_200_then_the_row_the_iot_device_and_the_three_queries(sip):
    sip.services.configs[DEVICE] = config()
    sip.services.channels[DEVICE] = [object()]  # the device has channels
    sip.services.iot[DEVICE] = SimpleNamespace(status=4)
    deliver(sip, RequestEvent(parse(authorized()), None, PEER))
    code, text, _ = sip.provider.responses[0]
    assert code == Response.OK
    assert re.sub(r"Date: [\dT.:-]+", "Date: T", text) == (
        "SIP/2.0 200 OK\r\n"
        "CSeq: 1 REGISTER\r\n"
        "Call-ID: 524024047\r\n"
        f"From: <sip:{DEVICE}@3402000000>;tag=1139234\r\n"
        f"To: <sip:{DEVICE}@3402000000>\r\n"
        "Via: SIP/2.0/UDP 127.0.0.1:40664;rport=40664;branch=z9hG4bK903424917;received=127.0.0.1\r\n"
        "Date: T\r\n"
        f"Contact: <sip:{DEVICE}@127.0.0.1:40664>\r\n"
        "Expires: 3600\r\n"
        "Content-Length: 0\r\n\r\n"
    )
    device = sip.services.devices[DEVICE]
    assert (device.ip, device.port, device.hostAddress, device.transport, device.streamMode) == ("127.0.0.1", 40664, "127.0.0.1:40664", "UDP", "UDP")
    assert device.registerTime is not None
    assert sip.services.iot[DEVICE].status == 3
    assert [name for name, *_ in sip.services.calls] == ["updateDevice", "updateDeviceStatusAndLocation"]
    assert [re.search(rb"<CmdType>(\w+)</CmdType>", r.getRawContent()).group(1) for r in sip.provider.requests] == [b"DeviceInfo", b"Catalog", b"Alarm"]
    assert sip.provider.requests[2].getMethod() == "SUBSCRIBE"
    assert sip.provider.requests[2].getHeader("Event").encode() == "Event: presemce"


def test_a_device_added_by_the_registration_goes_to_the_admin_under_the_product_and_then_stumbles(sip):
    """iotdev = new Device() after insertDeviceAuto: its status is null too, so a first
    registration of a product's device ends the same way (onRegister runs on the next one, when
    the row exists)."""
    sip.services.configs[DEVICE] = config()
    sip.services.channels[DEVICE] = [object()]
    with pytest.raises(NullPointerException):
        deliver(sip, RequestEvent(parse(authorized()), None, PEER))
    assert ("insertDeviceAuto", DEVICE, 1, 88) in sip.services.calls
    assert sip.provider.requests == []


def test_a_registration_whose_iot_device_cannot_be_added_is_a_null_pointer(sip):
    """The yml default config has no product: insertDeviceAuto fails, iotdev is a fresh Device
    whose status is null — iotdev.getStatus() != 3 unboxes it."""
    sip.services.configs[DEVICE] = config(productId=None)
    sip.services.channels[DEVICE] = [object()]
    with pytest.raises(NullPointerException):
        deliver(sip, RequestEvent(parse(authorized()), None, PEER))
    assert status_lines(sip) == ["SIP/2.0 200 OK"]  # the answer went out first
    assert sip.provider.requests == []  # onRegister never ran


def test_the_system_password_registers_too_and_an_expiry_0_logs_out(sip):
    sip.services.configs[DEVICE] = config(password="another")
    registered = authorized(password="admin123456")
    deliver(sip, RequestEvent(parse(registered), None, PEER))
    assert status_lines(sip) == ["SIP/2.0 200 OK"]
    assert [name for name, *_ in sip.services.calls] == ["updateDevice"]
    sip.services.calls.clear()
    deliver(sip, RequestEvent(parse(registered.replace("Expires: 3600", "Expires: 0")), None, PEER))
    assert status_lines(sip)[-1] == "SIP/2.0 200 OK"
    assert sip.services.calls == []  # 注销成功: nothing is written


# ---- what the NIST stack does around the listener (the dialog filter and the transaction rules)


def request_of(method: str, branch: str, body: str = "") -> Request:
    lines = [
        f"{method} sip:34020000002000000001@127.0.0.1:5061 SIP/2.0",
        f"Via: SIP/2.0/UDP 127.0.0.1:{PEER[1]};rport;branch={branch}",
        f"From: <sip:{DEVICE}@3402000000>;tag=journey1",
        "To: <sip:34020000002000000001@3402000000>",
        "Call-ID: 11223344556677889900112233445566",
        f"CSeq: 1 {method}",
        "Max-Forwards: 70",
        f"Content-Length: {len(body)}",
    ]
    return parse("\n".join(lines) + ("\n\n" + body if body else ""))


def test_the_stack_answers_outside_a_dialog_as_the_nist_dialog_filter_does(live, monkeypatch):
    sent: list[str] = []
    dispatched: list = []
    monkeypatch.setattr(live, "_send", lambda data, target: sent.append(data.decode("gb2312")))
    monkeypatch.setattr(live, "_dispatch", lambda call: dispatched.append(call))

    live._request_arrived(request_of("BYE", "z9hG4bKbye1"), PEER)
    assert sent[-1].startswith("SIP/2.0 481 Call leg/Transaction does not exist\r\n")
    assert "To: <sip:34020000002000000001@3402000000>\r\n" in sent[-1]  # no To tag added
    assert dispatched == []  # the listener never hears the BYE

    live._request_arrived(request_of("CANCEL", "z9hG4bKcancel1"), PEER)
    assert sent[-1].startswith("SIP/2.0 481 Call leg/Transaction does not exist\r\n")
    assert dispatched == []

    live._request_arrived(request_of("NOTIFY", "z9hG4bKnotify1"), PEER)
    assert sent[-1].startswith("SIP/2.0 481 Subscription does not exist\r\n")
    assert dispatched == []

    live._request_arrived(request_of("ACK", "z9hG4bKack1"), PEER)
    assert len(sent) == 3  # an ACK is not answered by the stack ...
    assert len(dispatched) == 1  # ... but the listener hears it, without a transaction
    request = request_of("ACK", "z9hG4bKack1")
    with pytest.raises(TransactionUnavailableException) as caught:
        live.getNewServerTransaction(request)
    assert caught.value.message == "Cannot create Server transaction for ACK"

    live._request_arrived(request_of("INVITE", "z9hG4bKinvite1", "v=0\r\n"), PEER)
    assert sent[-1].startswith("SIP/2.0 100 Trying\r\n")
    assert len(dispatched) == 2

    live._request_arrived(request_of("INVITE", "z9hG4bKinvite1", "v=0\r\n"), PEER)  # retransmission
    assert sent[-1].startswith("SIP/2.0 100 Trying\r\n")
    assert len(dispatched) == 2  # not dispatched twice


def test_a_2xx_to_an_invite_without_a_contact_header_is_the_sip_exception():
    request = request_of("INVITE", "z9hG4bKinvite2", "v=0\r\n")
    transaction = ServerTransaction(request, PEER)
    response = SipFactory.getInstance().createMessageFactory().createResponse(Response.OK, request)
    with pytest.raises(SipException) as caught:
        transaction.sendResponse(response)
    assert caught.value.message == "Contact Header is mandatory for the OK to the INVITE"


def test_the_jain_reason_phrases_are_the_stack_s_own():
    factory = SipFactory.getInstance().createMessageFactory()
    assert factory.createResponse(400, request_of("MESSAGE", "z9hG4bK1")).reasonPhrase == "Bad request"
    assert factory.createResponse(404, request_of("MESSAGE", "z9hG4bK2")).reasonPhrase == "Not found"
    assert factory.createResponse(415, request_of("MESSAGE", "z9hG4bK3")).reasonPhrase == "Unsupported media type"
    assert factory.createResponse(481, request_of("BYE", "z9hG4bK4")).reasonPhrase == "Call leg/Transaction does not exist"
    assert factory.createResponse(499, request_of("BYE", "z9hG4bK5")).reasonPhrase == "Unknown Status"
