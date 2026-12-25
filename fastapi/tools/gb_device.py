"""A fake GB28181 device over UDP, for the SIP journey: it registers (the digest of the 401
challenge), answers the platform's requests and sends what the journey asks for.  Every
datagram sent and received is kept as text (CRLF line ends), in order.

    device = FakeDevice(("127.0.0.1", 5062), "11010100001320000001")
    device.register()              # 401, then the 200 with the digest
    device.answer_pending()        # 200 to the DeviceInfo / Catalog queries and the SUBSCRIBE
    device.respond(DEVICE_INFO)    # a Response MESSAGE
    device.notify(KEEPALIVE)       # a Notify MESSAGE
    device.sent, device.received   # what went over the socket
"""

from __future__ import annotations

import hashlib
import random
import re
import socket
import time

DOMAIN = "3402000000"
SERVER_ID = "34020000002000000001"
PASSWORD = "12345678"
SERVER_PORT = "5061"  # the port the platform names in its requests (not the one it binds here)


def md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


def split_message(wire: bytes) -> dict:
    """A SIP datagram: method or status, the headers as (name, value) pairs in wire order, body."""
    head, _, body = wire.partition(b"\r\n\r\n")
    lines = head.decode("gb2312", "replace").split("\r\n")
    headers = []
    for line in lines[1:]:
        if ":" in line:
            name, _, value = line.partition(":")
            headers.append((name.strip(), value.strip()))
    return {"start": lines[0], "headers": headers, "body": body.decode("gb2312", "replace")}


def header(message: dict, name: str) -> str | None:
    for key, value in message["headers"]:
        if key.lower() == name.lower():
            return value
    return None


def param(text: str | None, key: str) -> str:
    """The value of a header or digest parameter, quoted or bare."""
    if text is None:
        return ""
    match = re.search(rf'(^|[;,;\s]){key}\s*=\s*(?:"([^"]*)"|([^";,\s]+))', text, re.IGNORECASE)
    return (match.group(2) or match.group(3) or "") if match else ""


DEVICE_INFO = """<?xml version="1.0" encoding="GB2312"?>
<Response>
<CmdType>DeviceInfo</CmdType>
<SN>{sn}</SN>
<DeviceID>{device}</DeviceID>
<Result>OK</Result>
<DeviceName>TestCamera</DeviceName>
<Manufacturer>Hikvision</Manufacturer>
<Model>IP Camera</Model>
<Firmware>V1.0</Firmware>
</Response>"""

CATALOG = """<?xml version="1.0" encoding="GB2312"?>
<Response>
<CmdType>Catalog</CmdType>
<SN>{sn}</SN>
<DeviceID>{device}</DeviceID>
<SumNum>2</SumNum>
<DeviceList Num="2">
<Item>
<DeviceID>34020000001320000001</DeviceID>
<Name>Camera 01</Name>
<Manufacturer>Hikvision</Manufacturer>
<Model>IP Camera</Model>
<Owner>Owner</Owner>
<CivilCode>3402000000</CivilCode>
<Address>Address</Address>
<Port>30000</Port>
<Parental>0</Parental>
<ParentID>34020000002000000001</ParentID>
<PTZType>1</PTZType>
<Longitude>116.4074</Longitude>
<Latitude>39.9042</Latitude>
<Status>ON</Status>
</Item>
<Item>
<DeviceID>34020000001320000002</DeviceID>
<Name>Camera 02</Name>
<Status>OFF</Status>
</Item>
</DeviceList>
</Response>"""

KEEPALIVE = """<?xml version="1.0" encoding="GB2312"?>
<Notify>
<CmdType>Keepalive</CmdType>
<SN>{sn}</SN>
<DeviceID>{device}</DeviceID>
<Status>OK</Status>
</Notify>"""

ALARM = """<?xml version="1.0" encoding="GB2312"?>
<Notify>
<CmdType>Alarm</CmdType>
<SN>{sn}</SN>
<DeviceID>{device}</DeviceID>
<AlarmPriority>4</AlarmPriority>
<AlarmMethod>2</AlarmMethod>
<AlarmTime>2026-12-25T16:00:00</AlarmTime>
<AlarmDescription>motion detected</AlarmDescription>
<Longitude>116.4074</Longitude>
<Latitude>39.9042</Latitude>
<Info>
<AlarmType>1</AlarmType>
</Info>
</Notify>"""


class FakeDevice:
    def __init__(
        self,
        server: tuple[str, int],
        device_id: str,
        *,
        password: str = PASSWORD,
        domain: str = DOMAIN,
        server_id: str = SERVER_ID,
    ) -> None:
        self.server, self.device_id, self.password = server, device_id, password
        self.domain, self.server_id = domain, server_id
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        self.sent: list[str] = []
        self.received: list[str] = []
        # drawn values are the same on every run for a device (either backend sees the same
        # requests); each device has its own sequence so two never share a branch or a tag
        self.sequence = random.Random(int(hashlib.md5(device_id.encode()).hexdigest()[:8], 16))

    def close(self) -> None:
        self.socket.close()

    # -- the socket

    def send(self, text: str) -> None:
        wire = text.replace("\n", "\r\n") if "\r\n" not in text else text
        if not wire.endswith("\r\n"):
            wire += "\r\n"  # a datagram must end with CRLF: a stack drops a header otherwise
        self.socket.sendto(wire.encode("gb2312"), self.server)
        self.sent.append(wire)

    def recv(self, timeout: float = 3.0) -> str | None:
        self.socket.settimeout(timeout)
        try:
            data, _ = self.socket.recvfrom(65535)
        except socket.timeout:
            return None
        text = data.decode("gb2312", "replace")
        self.received.append(text)
        return text

    def drain(self, seconds: float = 1.0) -> list[str]:
        """Everything that arrives within the time (the platform's requests, retransmits)."""
        out: list[str] = []
        deadline = time.monotonic() + seconds
        while True:
            text = self.recv(max(0.05, deadline - time.monotonic()))
            if text is None or time.monotonic() > deadline:
                break
            out.append(text)
        return out

    def _tag(self) -> str:
        return str(self.sequence.randint(1000000, 1999999))

    def _branch(self) -> str:
        return f"z9hG4bK{self.sequence.randint(100000000, 1999999999)}"

    # -- what the device sends

    def register(self, expires: int = 3600, *, password: str | None = None, nonce: str | None = None) -> str:
        """A REGISTER; with a nonce, carrying the digest for the password given (the device's
        own by default)."""
        lines = [
            f"REGISTER sip:{self.server_id}@{self.domain} SIP/2.0",
            f"Via: SIP/2.0/UDP 127.0.0.1:{self.port};rport;branch={self._branch()}",
            f"From: <sip:{self.device_id}@{self.domain}>;tag={self._tag()}",
            f"To: <sip:{self.device_id}@{self.domain}>",
            f"Call-ID: {self.sequence.randint(100000000, 1999999999)}",
            "CSeq: 1 REGISTER",
            f"Contact: <sip:{self.device_id}@127.0.0.1:{self.port}>",
            "Max-Forwards: 70",
            f"Expires: {expires}",
        ]
        if nonce is not None:
            lines.append("Authorization: " + self._digest("REGISTER", f"sip:{self.server_id}@{self.domain}", nonce, password or self.password))
        lines.append("Content-Length: 0")
        text = "\n".join(lines)
        self.send(text)
        return text

    def _digest(self, method: str, uri: str, nonce: str, password: str, nc: str = "00000001") -> str:
        """The RFC 2617 form devices send: qop=auth with nc and cnonce."""
        ha1, ha2 = md5(f"{self.device_id}:{self.domain}:{password}"), md5(f"{method}:{uri}")
        cnonce = "0a4f113b"
        response = md5(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}")
        return (
            f'Digest username="{self.device_id}", realm="{self.domain}", nonce="{nonce}", uri="{uri}", '
            f'cnonce="{cnonce}", nc={nc}, qop=auth, response="{response}", algorithm=MD5'
        )

    def request(self, method: str, body: str, *, content_type: str = "APPLICATION/MANSCDP+xml", extra: list[str] | None = None) -> str:
        """A request to the platform with a body (MESSAGE, BYE...)."""
        lines = [
            f"{method} sip:{self.server_id}@127.0.0.1:{SERVER_PORT} SIP/2.0",
            f"Via: SIP/2.0/UDP 127.0.0.1:{self.port};rport;branch={self._branch()}",
            f"From: <sip:{self.device_id}@{self.domain}>;tag={self._tag()}",
            f"To: <sip:{self.server_id}@{self.domain}>",
            f"Call-ID: {self.sequence.randint(100000000, 1999999999)}",
            f"CSeq: {self.sequence.randint(1, 9)} {method}",
            "Max-Forwards: 70",
            f"Contact: <sip:{self.device_id}@127.0.0.1:{self.port}>",
        ]
        if extra:
            lines.extend(extra)
        if content_type:
            lines.append(f"Content-Type: {content_type}")
        wire_body = body.replace("\n", "\r\n")  # the bytes that go out: the length counts them
        lines.append(f"Content-Length: {len(wire_body.encode('gb2312'))}")
        text = "\n".join(lines) + "\n\n" + wire_body
        self.send(text)
        return text

    def respond(self, body: str) -> str:
        return self.request("MESSAGE", body.format(sn=self.sequence.randint(1, 9999), device=self.device_id))

    def notify(self, body: str) -> str:
        return self.request("MESSAGE", body.format(sn=self.sequence.randint(1, 9999), device=self.device_id))

    # -- what the device answers

    def answer(self, request_text: str, status: str = "200 OK", *, extra: list[str] | None = None) -> str | None:
        """The response to a request the platform sent: its Via, From, Call-ID and CSeq copied,
        its To given a tag.  None when the datagram was not a request."""
        message = split_message(request_text.encode("gb2312"))
        if not message["start"].startswith(("MESSAGE", "SUBSCRIBE", "INVITE", "BYE", "INFO", "NOTIFY", "ACK")):
            return None
        lines = [f"SIP/2.0 {status}"]
        for name, value in message["headers"]:
            if name.lower() in ("via", "from", "call-id", "cseq", "record-route"):
                lines.append(f"{name}: {value}")
            elif name.lower() == "to":
                tag = param(value, "tag")
                lines.append(f"To: {value}" + ("" if tag else f";tag={self._tag()}"))
        lines.extend(extra or [])
        lines.append("Content-Length: 0")
        text = "\n".join(lines)
        self.send(text)
        return text

    def answer_pending(self, seconds: float = 1.5) -> list[str]:
        """200 to every request that arrives within the time; returns them."""
        answered: list[str] = []
        for text in self.drain(seconds):
            if self.answer(text) is not None:
                answered.append(text)
        return answered


def requests(texts: list[str], method: str) -> list[dict]:
    """The datagrams of the list that are requests of the method, parsed."""
    return [
        split_message(text.encode("gb2312"))
        for text in texts
        if text.split(" ", 1)[0] == method
    ]
