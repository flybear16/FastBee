#!/usr/bin/env python3
"""The embedded MQTT broker's journey on both backends: a "server" client, a "web" client and
device clients (simple authentication, encrypted authentication, an unknown serial number that
auto-adds the device, the authentication limiter) connect to the two brokers — the oracle's on
localhost:1885 and WebSocket 8084/mqtt, the candidate's on 1886 and 8086/mqtt — subscribe,
publish at the three QoS levels, retain, ping and disconnect.  Compared per step: the CONNACK
and SUBACK codes, the messages a subscriber receives (topic, payload, QoS, retain flag, in
order), the rows of iot_device and the online/offline logs (iot_event_log, the table the
platform's saveDeviceLog routes those log types to, plus iot_device_log which stays empty on
both sides), the Redis keys (device:online:list with its members, the message:* counters,
mqtt:auth:fail:*), and GET /iot/mqtt/clients (the isClient=1 list strictly, and from R2 the unfiltered list too:
both brokers hold the platform's own server-<millis> client once the runtime is ported).

The R2 section runs the platform's publishes and the uplink: the service invocation and its
shadow branch, the device data synchronization, the webhooks' status and shadow publishes —
each compared by the frames the observer device receives (topic, payload bytes, QoS, retain)
with the message:* counters, the iot_function_log row and the TSLV value cache — then the
property posts (values, unknown model id, an unparseable payload), and the event/info/ntp
posts the embedded broker only routes.  Uplink steps send array or non-object payloads: the
seed's Groovy script throws on those, so the message reaches the parse unchanged on both
sides (the script itself is unit R3).

Masked: the times, the ids the two runs draw (the auto-added device's name number, the
server-<millis> client id of the oracle's own client), and the ports; the ip addresses only
where the step does not set one itself.

Usage (from the fastapi/ project dir, with both backends running):
    uv run python tools/broker_journey.py                # restores fastbee_oracle/candidate
    uv run python tools/broker_journey.py --no-restore   # the databases are already at the seed

The exit status is 1 when anything differs.  Both sides' records are kept under
.run/broker-journey/.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import socket
import struct
import sys
import threading
import time
from pathlib import Path

import httpx
import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402
import paho.mqtt.client as mqtt  # noqa: E402
from paho.mqtt.client import CallbackAPIVersion  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / ".run/broker-journey"
# base url, harness redis index, database, broker tcp port, broker websocket port
SIDES = {
    "oracle": ("http://localhost:8091", 0, "fastbee_oracle", 1885, 8084),
    "candidate": ("http://localhost:8090", 1, "fastbee_candidate", 1886, 8086),
}
SERVER_USER = "fastbee-server"
HOP = {"date", "server", "connection", "transfer-encoding", "content-length", "keep-alive", "x-powered-by"}
STAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SNOWFLAKE = re.compile(r"(?<![\d.A-Za-z_])\d{18,19}(?![\d.])")
SERVER_ID = re.compile(r"server-\d{10,}")
DRAWN = re.compile(r"\d{2}\Z")

TOKENS = {}
for _line in (Path(__file__).resolve().parent / "harness_tokens.env").read_text().splitlines():
    if _line.strip() and not _line.startswith("#") and "=" in _line:
        _key, _value = _line.split("=", 1)
        TOKENS[_key] = _value
SERVER_PASSWORD = TOKENS["FASTBEE_MQTT_SERVER_PASSWORD"]

SQL = {
    "devices": (
        "SELECT device_id, product_id, serial_number, device_name, status, network_ip, active_time, "
        "is_shadow, rssi, location_way, tenant_id FROM iot_device ORDER BY device_id"
    ),
    "event_logs": (
        "SELECT log_id, device_id, serial_number, log_value, remark, identify, log_type, mode, "
        "create_time, tenant_id FROM iot_event_log ORDER BY log_id"
    ),
    "device_logs": (
        "SELECT log_id, device_id, serial_number, log_value, remark, identify, log_type, mode, "
        "create_time, tenant_id FROM iot_device_log ORDER BY log_id"
    ),
    "uplink_logs": (
        "SELECT log_id, device_id, device_name, serial_number, log_value, remark, identify, log_type, "
        "mode, is_monitor, model_name, user_id, user_name, tenant_id, tenant_name, create_by, create_time "
        "FROM iot_device_log ORDER BY log_id"
    ),
    "function_logs": (
        "SELECT id, fun_type, fun_value, identify, serial_number, show_value, result_msg, result_code, "
        "message_id, model_name, create_time, mode, user_id FROM iot_function_log ORDER BY id"
    ),
    "products": (
        "SELECT product_id, mqtt_account, mqtt_password, mqtt_secret, vertificate_method, "
        "is_authorize, status FROM iot_product ORDER BY product_id"
    ),
}


# ---------------------------------------------------------------- helpers


def db_rows(database: str, sql: str) -> list:
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql)
            return cursor.fetchall()
    finally:
        connection.close()


def jsonable(value):
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ")
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def norm(value):
    """Without what two runs draw at different moments: times, snowflake ids, the oracle's own
    server-<millis> client id."""
    if isinstance(value, dict):
        return {key: norm(item) for key, item in value.items()}
    if isinstance(value, list):
        return [norm(item) for item in value]
    if isinstance(value, str):
        value = DATE.sub("<date>", STAMP.sub("<ts>", SNOWFLAKE.sub("<id>", value)))
        return SERVER_ID.sub("server-<millis>", value)
    return value


def diff_json(left, right, path="") -> list[str]:
    out = []
    if isinstance(left, dict) and isinstance(right, dict):
        if list(left) != list(right):
            out.append(f"{path}: key order {list(left)} != {list(right)}")
        for key in left.keys() | right.keys():
            if key not in left or key not in right:
                out.append(f"{path}.{key}: only in {'the oracle' if key in left else 'the candidate'}")
            else:
                out += diff_json(left[key], right[key], f"{path}.{key}")
    elif isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            out.append(f"{path}: length {len(left)} != {len(right)}")
        for index, (x, y) in enumerate(zip(left, right)):
            out += diff_json(x, y, f"{path}[{index}]")
    elif left != right:
        out.append(f"{path}: {str(left)[:200]!r} != {str(right)[:200]!r}")
    return out


def without_drawn_names(rows: list, seed_ids: set) -> list:
    """A device the journey's authentication added is named after its product plus a number the
    backend draws from 10 to 99 (insertDeviceAuto): that number is masked."""
    out = []
    for row in rows:
        if row.get("device_id") not in seed_ids and isinstance(row.get("device_name"), str):
            row = {**row, "device_name": DRAWN.sub("<drawn>", row["device_name"])}
        out.append(row)
    return out


def online_list(index: int) -> dict:
    client = harness.harness_redis(index)
    members = {}
    for member in client.zrange("device:online:list", 0, -1, withscores=True):
        name = member[0].decode() if isinstance(member[0], bytes) else member[0]
        members[name] = round(member[1])
    return members


def counters(index: int) -> dict:
    client = harness.harness_redis(index)
    out = {}
    for key in (
        "message:send:total", "message:receive:total", "message:retain:total", "message:subscribe:total",
        "message:receive:today", "message:send:today", "messages:connect:count", "message:auth:total",
        "message:connect:total", "message:topic:total",
    ):
        raw = client.get(key)
        out[key] = raw.decode() if isinstance(raw, bytes) else raw
    return out


def settled_counters(index: int, quiet: float = 0.4, limit: float = 6.0) -> dict:
    """counters() once the broker has applied what is in flight: the same reading twice, quiet
    apart.  The broker counts a publish in two steps (receive:total, then receive:today), and a
    platform publish reaches its counters on the broker's thread after the HTTP answer — a
    reading taken in between shows one side a count behind."""
    deadline = time.monotonic() + limit
    last = counters(index)
    while time.monotonic() < deadline:
        time.sleep(quiet)
        now = counters(index)
        if now == last:
            return now
        last = now
    return last


def tslv(index: int, product_id: int, sn: str) -> dict:
    """The device's cached model values, TSLV:{productId}_{SN-UPPER}: field -> the ValueItem
    JSON (the masked times inside are norm's work)."""
    client = harness.harness_redis(index)
    raw = client.hgetall(f"TSLV:{product_id}_{sn.upper()}")
    out = {}
    for field, value in raw.items():
        name = field.decode() if isinstance(field, bytes) else field
        text = value.decode() if isinstance(value, bytes) else value
        out[name] = text
    return out


def client_rows(side: Side) -> list:
    """GET /iot/mqtt/clients without isClient: every session of the broker's map, the platform's
    own server-<millis> among them.  Java paginates an unordered ConcurrentHashMap, so the rows
    are sorted by clientId and a session's topics (another map's values, the subscription set)
    by name before the strict comparison; the web principal's sessionId is the login session
    uuid each side drew."""
    listed = side.client.get(
        "/iot/mqtt/clients", params={"serverCode": "MQTT", "pageSize": 100, "pageNum": 1},
        headers=side.headers(),
    ).json()
    rows = listed.get("data") or []
    for row in rows:
        principal = row.get("principal")
        if isinstance(principal, dict) and principal.get("sessionId"):
            principal["sessionId"] = "<jwt-session>"
        topics = row.get("topics") or []
        topics.sort(key=lambda topic: str(topic.get("topicName")))
    rows.sort(key=lambda row: str(row.get("clientId")))
    return {"total": listed.get("total"), "rows": rows}


def fail_keys(index: int) -> dict:
    """The mqtt:auth:fail:* counters with their TTLs."""
    client = harness.harness_redis(index)
    out = {}
    for key in sorted(client.scan_iter(match="mqtt:auth:fail:*")):
        name = key.decode() if isinstance(key, bytes) else key
        raw = client.get(name)
        out[name] = [raw.decode() if isinstance(raw, bytes) else raw, client.ttl(name)]
    return out


def fail_key_issues(oracle: dict, candidate: dict) -> list[str]:
    if set(oracle) != set(candidate):
        return [
            f"keys differ: only oracle {sorted(set(oracle) - set(candidate))}, "
            f"only candidate {sorted(set(candidate) - set(oracle))}"
        ]
    issues = []
    for key in sorted(oracle):
        if oracle[key][0] != candidate[key][0]:
            issues.append(f"{key}: counter {oracle[key][0]!r} != {candidate[key][0]!r}")
        if abs((oracle[key][1] or -2) - (candidate[key][1] or -2)) > 3:  # the windows arm a moment apart
            issues.append(f"{key}: ttl {oracle[key][1]} != {candidate[key][1]}")
    return issues


def aes_encrypt(plain: str, key: str) -> str:
    """The Java AESUtils.encrypt of a password the encrypted authentication accepts."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7

    padder = PKCS7(128).padder()
    padded = padder.update(plain.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key.encode("utf-8")), modes.CBC(b"wumei-smart-open")).encryptor()
    return base64_of(encryptor.update(padded) + encryptor.finalize())


def base64_of(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode()


# ---------------------------------------------------------------- the MQTT client of a step


class Client:
    """One paho client of a step: the connect result, the subacks, the received messages."""

    def __init__(self, side: "Side", client_id: str, port: int | None = None, transport: str = "tcp"):
        self.side = side
        self.client_id = client_id
        self.connect_code: int | None = None  # the CONNACK return code, None when none arrived
        self.session_present: bool | None = None
        self.subacks: dict[int, list] = {}
        self.messages: list[dict] = []
        self.disconnected = threading.Event()
        self.closed_by_peer = False
        self._lock = threading.Lock()
        # reconnect_on_failure=False: a client the broker closed must stay closed, and paho's
        # loop_stop() joins a thread that would otherwise reconnect and never end
        self._client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
            transport=transport,
            reconnect_on_failure=False,
        )
        if transport == "websockets":
            self._client.ws_set_options(path=side.ws_path)
        self._client.on_connect = self._on_connect
        self._client.on_subscribe = self._on_subscribe
        self._client.on_message = self._on_message
        self._client.on_disconnect = self._on_disconnect
        self._port = port or (side.ws_port if transport == "websockets" else side.broker_port)

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        with self._lock:
            self.connect_code = int(rc.value) if rc.is_failure or rc.value else int(rc.value)
            self.session_present = bool(flags.session_present) if hasattr(flags, "session_present") else None

    def _on_subscribe(self, client, userdata, mid, reason_codes, properties=None):
        with self._lock:
            self.subacks[mid] = [
                (int(rc.value) if hasattr(rc, "value") else int(rc)) for rc in reason_codes
            ]

    def _on_message(self, client, userdata, msg):
        with self._lock:
            self.messages.append(
                {"topic": msg.topic, "payload": msg.payload.decode("utf-8", "replace"), "qos": msg.qos,
                 "retain": msg.retain}
            )

    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        self.disconnected.set()

    def connect(self, username: str | None, password: str | None, wait: float = 6.0) -> int | None:
        self._client.username_pw_set(username, password)
        self._client.connect("localhost", self._port, keepalive=60)
        self._client.loop_start()
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if self.connect_code is not None:
                return self.connect_code
            if self.disconnected.is_set():
                return None
            time.sleep(0.02)
        return self.connect_code

    def subscribe(self, topic: str, qos: int = 1, wait: float = 5.0) -> list | None:
        result, mid = self._client.subscribe(topic, qos)
        if result != mqtt.MQTT_ERR_SUCCESS:
            return None
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            with self._lock:
                if mid in self.subacks:
                    return self.subacks[mid]
            time.sleep(0.02)
        return None

    def publish(self, topic: str, payload, qos: int = 1, wait: float = 5.0) -> bool:
        info = self._client.publish(topic, payload, qos)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            return False
        if qos == 0:
            return True
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if info.is_published():
                return True
            time.sleep(0.02)
        return info.is_published()

    def wait_messages(self, count: int, wait: float = 5.0) -> list[dict]:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            with self._lock:
                if len(self.messages) >= count:
                    return list(self.messages)
            time.sleep(0.02)
        with self._lock:
            return list(self.messages)

    def is_connected(self) -> bool:
        return self._client.is_connected()

    def wait_socket_closed(self, wait: float = 6.0) -> bool:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if not self.is_connected() or self.disconnected.is_set():
                return True
            time.sleep(0.05)
        return not self.is_connected()

    def disconnect(self, wait: float = 5.0) -> None:
        try:
            self._client.disconnect()
        except Exception:  # noqa: BLE001 -- an already dead socket
            pass
        self.disconnected.wait(wait)
        self._client.loop_stop()

    def kill(self) -> None:
        """A crashed client: its socket closes without a DISCONNECT, so the broker keeps the
        session (it has no channelInactive).  paho's loop thread is stopped by a helper thread
        with a bound: loop_stop() joins it without one."""
        try:
            sock = self._client.socket()
            if sock is not None:
                sock.close()
            self._client.disconnect()
        except Exception:  # noqa: BLE001 -- an already dead socket
            pass
        stopper = threading.Thread(target=self._client.loop_stop, daemon=True)
        stopper.start()
        stopper.join(8)


def raw_connect(port: int, packet: bytes, read_wait: float = 3.0) -> bytes | None:
    """One raw packet on a plain socket, what comes back, the socket closed after."""
    with socket.create_connection(("localhost", port), timeout=read_wait) as sock:
        sock.sendall(packet)
        sock.settimeout(read_wait)
        try:
            return sock.recv(4096)
        except socket.timeout:
            return None


def _mqtt_string(value: bytes) -> bytes:
    return struct.pack(">H", len(value)) + value


def raw_web_publish_closed(port: int, jwt: str, topic: str, read_wait: float = 5.0) -> dict:
    """A web CONNECT with the JWT as the password, then a PUBLISH paho refuses to build (the
    topic carries wildcards): what the broker answers, and whether it closes the connection —
    the MQTT 3.1.1 denied publish has no negative PUBACK."""
    variable = b"\x00\x04MQTT\x04\xc2\x00\x3c"
    payload = _mqtt_string(b"web-raw") + _mqtt_string(b"web") + _mqtt_string(jwt.encode())
    body = variable + payload
    packet = bytes([0x10, len(body)]) + body
    publish_body = _mqtt_string(topic.encode()) + struct.pack(">H", 1)
    publish = bytes([0x32, len(publish_body)]) + publish_body
    out: dict = {"connack": None, "after_publish": None}
    with socket.create_connection(("localhost", port), timeout=read_wait) as sock:
        sock.sendall(packet)
        sock.settimeout(4.0)
        try:
            connack = sock.recv(4)
            out["connack"] = connack.hex()
        except socket.timeout:
            return out
        sock.sendall(publish)
        sock.settimeout(read_wait)
        try:
            reply = sock.recv(4096)
            out["after_publish"] = reply.hex() if reply else "closed"
        except socket.timeout:
            out["after_publish"] = None
    return out


# ---------------------------------------------------------------- one side of the journey


class Side:
    def __init__(self, name: str, base: str, redis_index: int, database: str, broker_port: int, ws_port: int):
        self.name = name
        self.base = base
        self.redis_index = redis_index
        self.database = database
        self.broker_port = broker_port
        self.ws_port = ws_port
        self.ws_path = "/mqtt"
        self.client = httpx.Client(base_url=base, timeout=60, trust_env=False)
        self.token = harness.login(self.client, redis_index, harness.HARNESS_REDIS[1])
        self.t0 = time.time()
        self.clock = time.monotonic()
        self.record: dict = {"steps": [], "notes": []}
        self._clients: list[Client] = []

    def headers(self, extra: dict | None = None) -> dict:
        out = {"Authorization": f"Bearer {self.token}"}
        out.update(extra or {})
        return out

    def mqtt(self, client_id: str, port: int | None = None, transport: str = "tcp") -> Client:
        client = Client(self, client_id, port, transport)
        self._clients.append(client)
        return client

    def cleanup(self) -> None:
        for client in self._clients:
            client.kill()

    def sql(self, what: str) -> list:
        return jsonable(db_rows(self.database, SQL[what]))

    def note(self, text: str) -> None:
        self.record["notes"].append(text)


def snapshot(side: Side, seed_ids: set | None = None) -> dict:
    devices = side.sql("devices")
    if seed_ids is not None:
        devices = without_drawn_names(devices, seed_ids)
    return {
        "devices": devices,
        "event_logs": side.sql("event_logs"),
        "device_logs": side.sql("device_logs"),
        # the two sides run one after the other, so a clock value is read relative to the side's
        # own start, and a counter's remaining life only as "still inside its window"
        "online": {name: round(score - side.t0) for name, score in online_list(side.redis_index).items()},
        "counters": settled_counters(side.redis_index),
        "fail_keys": {
            name: [value, "<ttl>" if isinstance(ttl, int) and 0 < ttl <= 60 else ttl]
            for name, (value, ttl) in fail_keys(side.redis_index).items()
        },
    }


# ---------------------------------------------------------------- the steps


def run(side: Side, seed_ids: set) -> None:
    side.t0 = time.time()  # the two sides run one after the other: each clock starts with its own run
    side.clock = time.monotonic()
    products = side.sql("products")
    published = [p for p in products if p["status"] == 2 and p["vertificate_method"]]
    product = published[0]
    sn = next(
        d["serial_number"] for d in side.sql("devices") if d["product_id"] == product["product_id"]
    )
    account = str(product["mqtt_account"] or "")
    mqtt_password = str(product["mqtt_password"] or "")
    mqtt_secret = str(product["mqtt_secret"] or "")
    product_id = product["product_id"]
    device_topic = f"/{product_id}/{sn}"

    def step(name: str, got) -> None:
        raw = harness.harness_redis(side.redis_index).get("message:receive:total")
        receive = raw.decode() if isinstance(raw, bytes) else raw
        now = time.monotonic()
        side.record["steps"].append(
            {"name": name, "receive": receive, "result": norm(jsonable(got)), "seconds": round(now - side.clock, 2)}
        )
        side.clock = now

    # ------------------------------------------------- the "server" client
    c = side.mqtt("server-journey")
    step("server connect", {"connack": c.connect(SERVER_USER, SERVER_PASSWORD), "session_present": c.session_present})
    # the server client may not subscribe to wildcards, and its exact topics need configuration
    step("server subscribe wildcard", c.subscribe("/+/+/property/post", 1))
    step("server subscribe exact", c.subscribe(device_topic + "/function/get", 1))
    # publishing a platform topic is allowed, an uplink topic is not: the close kills the connection
    step("server publish down topic", c.publish(device_topic + "/function/get", '{"id":"light","value":1}', 1))
    step("server publish up topic then closed", {
        "published": c.publish(device_topic + "/property/post", "x", 1),
        "socket_closed": c.wait_socket_closed(),
    })
    c.kill()

    step("server connect wrong password", side.mqtt("server-journey2").connect(SERVER_USER, "nope"))
    step("server connect wrong user", side.mqtt("server-journey3").connect("nobody", SERVER_PASSWORD))

    # ------------------------------------------------- the "web" client
    web = side.mqtt("web-journey")
    step("web connect with JWT", {"connack": web.connect("web", side.token), "session_present": web.session_present})
    step("web subscribe own device", web.subscribe(device_topic + "/property/post", 1))
    step("web subscribe wildcard", web.subscribe("/+/+/property/post", 1))
    step("web publish own device", web.publish(device_topic + "/property/post", "web says", 1))
    web.kill()
    # a publish paho refuses to build: the wildcard topic, denied and closed by the broker
    step("web publish wildcard then closed", raw_web_publish_closed(
        side.broker_port, side.token, "/+/+/property/post"
    ))

    step("web connect garbage JWT", side.mqtt("web-journey2").connect("web", "garbage-token"))

    # ------------------------------------------------- the device, simple authentication
    device = side.mqtt(f"S&{sn}&{product_id}&1")
    step("device connect", {"connack": device.connect(account, mqtt_password), "session_present": device.session_present})
    step("device subscribe exact", device.subscribe(device_topic + "/function/get", 1))
    step("device subscribe plus", device.subscribe(f"/{product_id}/+/function/get", 1))
    step("device subscribe hash", device.subscribe(f"/{product_id}/#", 1))
    step("device subscribe invalid filter then closed", {
        "suback": device.subscribe("no-slash", 1),
        "socket_closed": device.wait_socket_closed(),
    })
    device.kill()

    device = side.mqtt(f"S&{sn}&{product_id}&1")
    step("device reconnect", device.connect(account, mqtt_password))
    step("device subscribe down topic", device.subscribe(device_topic + "/function/get", 1))
    step("device publish qos0", device.publish(device_topic + "/function/get", "q0", 0))
    got = device.wait_messages(1)
    step("device receives own qos0", got)
    step("device publish qos1", device.publish(device_topic + "/function/get", "q1", 1))
    got = device.wait_messages(2)
    step("device receives own qos1", got)
    step("device publish qos2", device.publish(device_topic + "/function/get", "q2", 2))
    got = device.wait_messages(3)
    step("device receives own qos2", got)
    step("device pingreq", {
        "sent": device.publish(device_topic + "/function/get", "after-ping", 0),
        "received": device.wait_messages(4, wait=2.0),
    })

    # retained: the payload the store keeps is the zero-filled array of the length, as in Java
    step("device publish retained", device.publish(device_topic + "/property/get", "keep me", 1))
    time.sleep(0.3)
    late = side.mqtt(f"S&{sn}&{product_id}&1")
    late.connect(account, mqtt_password)
    step("late subscriber retained suback", late.subscribe(device_topic + "/property/get", 1))
    step("late subscriber receives retained", late.wait_messages(1))
    late.kill()
    step("device clears retained", device.publish(device_topic + "/property/get", "", 1))
    time.sleep(0.3)
    late2 = side.mqtt(f"S&{sn}&{product_id}&1")
    late2.connect(account, mqtt_password)
    step("late subscriber after clear", late2.subscribe(device_topic + "/property/get", 1))
    step("late subscriber receives nothing", late2.wait_messages(1, wait=1.0))
    late2.kill()

    snapshot_devices = snapshot(side)
    device.disconnect()
    time.sleep(0.6)
    step("device disconnect state", snapshot(side, seed_ids))

    # ------------------------------------------------- wrong password, unknown sn, encrypted
    step("device connect wrong password", side.mqtt(f"S&{sn}&{product_id}&1").connect(account, "nope"))
    unknown = side.mqtt(f"S&journey-broker-sn&{product_id}&1")
    step("device unknown sn auto-add", {"connack": unknown.connect(account, mqtt_password)})
    unknown.kill()

    if len(mqtt_secret) == 16:
        expire = int(time.time() * 1000) + 3_600_000
        enc = side.mqtt(f"E&{sn}&{product_id}&1")
        step("device encrypted connect", enc.connect(account, aes_encrypt(f"{mqtt_password}&{expire}", mqtt_secret)))
        enc.kill()
        expired = side.mqtt(f"E&{sn}&{product_id}&1")
        step("device encrypted expired", expired.connect(account, aes_encrypt(f"{mqtt_password}&1000", mqtt_secret)))
        expired.kill()

    step("malformed device client id", side.mqtt("S&only-two").connect("u", "p"))
    garbage = raw_connect(side.broker_port, bytes([0x36, 0x04, 0x00, 0x04, 0x61, 0x2f]))
    step("garbage packet answers nothing and closes", {
        "reply": (garbage or b"").hex() or None,
    })

    # ------------------------------------------------- the same device over WebSocket /mqtt
    over_ws = side.mqtt(f"S&{sn}&{product_id}&1", transport="websockets")
    step("device connect over websocket", {"connack": over_ws.connect(account, mqtt_password)})
    step("device subscribe over websocket", over_ws.subscribe(device_topic + "/function/get", 1))
    step("device publish over websocket", over_ws.publish(device_topic + "/function/get", "over ws", 1))
    step("device receives over websocket", over_ws.wait_messages(1))
    over_ws.disconnect()

    # ------------------------------------------------- the limiter
    for index in range(10):
        failing = side.mqtt(f"S&{sn}&{product_id}&1")
        failing.connect(account, "nope")
        failing.kill()
    limited = side.mqtt(f"S&{sn}&{product_id}&1")
    step("device blocked after ten failures", limited.connect(account, mqtt_password))
    limited.kill()

    # ------------------------------------------------- the same client id twice, the client
    # list with a live session, the kick-out
    first = side.mqtt(f"S&{sn}&{product_id}&1")
    first.connect(account, mqtt_password)
    second = side.mqtt(f"S&{sn}&{product_id}&1")
    second.connect(account, mqtt_password)
    step("same client id twice", {
        "first_socket_closed": first.wait_socket_closed(),
        "second_connack": second.connect_code,
    })
    time.sleep(0.4)
    # the configured code is MQTT, upper case: serverCode=mqtt answers an empty list on both
    listed = side.client.get(
        "/iot/mqtt/clients",
        params={"serverCode": "MQTT", "isClient": 1, "pageSize": 10, "pageNum": 1},
        headers=side.headers(),
    ).json()
    step("client list isClient with a live session", listed)
    by_id = side.client.get(
        "/iot/mqtt/clients",
        params={"clientId": f"S&{sn}&{product_id}&1", "serverCode": "MQTT"},
        headers=side.headers(),
    ).json()
    step("client list by clientId", by_id)
    step("kick out over http", side.client.get(
        "/iot/mqtt/client/out", params={"clientId": f"S&{sn}&{product_id}&1"}, headers=side.headers()
    ).json())
    time.sleep(0.6)
    step("after kick out state", snapshot(side, seed_ids))
    listed = side.client.get(
        "/iot/mqtt/clients",
        params={"serverCode": "MQTT", "isClient": 1, "pageSize": 10, "pageNum": 1},
        headers=side.headers(),
    ).json()
    step("client list isClient after the kick out", listed)
    # the unfiltered list is only noted: the oracle's own server-<millis> client (and its
    # server-* history, which no channelInactive ever removes) has no candidate counterpart
    unfiltered = side.client.get(
        "/iot/mqtt/clients", params={"serverCode": "MQTT", "pageSize": 20, "pageNum": 1}, headers=side.headers()
    ).json()
    side.note({"unfiltered client list": norm(jsonable(unfiltered))})

    # ------------------------------------------------- R2: the platform's own client, its
    # publishes and the uplink.  The run's device is the observer: it subscribes the topics the
    # platform publishes and the uplink topics, and the HTTP endpoints make the platform's
    # client put the frames on the broker.
    step("platform client session listed", client_rows(side))

    # the authentication limiter of the section above blocked the device for its 60 s window:
    # the observer waits for the fail keys to expire, or its CONNACK would be the refusal (the
    # keys are mqtt:auth:fail:{{peer}/{productId}}}}:device:{{sha256}} and ...:product; Redis
    # answers TTL 0 through the last half second of a key, so 0 still counts as present)
    limiter = harness.harness_redis(side.redis_index)

    def limited(key) -> bool:
        ttl = limiter.ttl(key)
        return ttl is not None and ttl != -2  # -2: the key is gone

    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        left = [
            key
            for key in limiter.scan_iter(match="mqtt:auth:fail:*")
            if f"/{product_id}}}" in (key.decode() if isinstance(key, bytes) else str(key)) and limited(key)
        ]
        if not left:
            break
        time.sleep(1.0)
    time.sleep(1.0)  # past the expiry Java reads the counters at

    observer = side.mqtt(f"S&{sn}&{product_id}&1")
    connack = observer.connect(account, mqtt_password)
    if connack != 0:
        # a refused observer subscribes to nothing and publishes nothing: every step below would
        # compare an empty answer with an empty answer
        raise SystemExit(f"{side.name}: the observer was refused, CONNACK {connack}")
    step("observer connect", {"connack": connack, "session_present": observer.session_present})
    seen = 0

    def received(count: int, wait: float = 6.0) -> list:
        nonlocal seen
        got = observer.wait_messages(seen + count, wait=wait)
        taken = got[seen:]
        seen += len(taken)
        return taken

    subscriptions = {}
    for suffix in (
        "/function/get", "/status/post", "/info/get", "/ntp/get", "/ws/service",
        "/event/post", "/info/post", "/ntp/post", "/property/get/simulate",
    ):
        # not the property posts themselves: a subscriber receives its own publish back (the
        # fanout runs before the uplink), and the value path is watched on /ws/service
        subscriptions[suffix] = observer.subscribe(device_topic + suffix, 1)
    step("observer subscribes", subscriptions)

    # the service invocation: funcSend builds the down message and publishes the encoded array
    # on /function/get at qos0, then stores the invocation log with what the broker answered
    invoke = lambda shadow, value: side.client.post(  # noqa: E731
        "/iot/runtime/service/invoke",
        json={
            "serialNumber": sn, "productId": product_id, "identifier": "switch",
            "remoteCommand": {"switch": value}, "type": 2, "isShadow": shadow,
        },
        headers=side.headers(),
    ).json()
    step("service invoke publishes function/get", {
        "response": invoke(False, True),
        "received": received(1),
        "counters": settled_counters(side.redis_index),
        "function_logs": norm(side.sql("function_logs")),
    })
    # the shadow branch: no frames, the shadow value into the cache and the front-end bridge
    step("service invoke shadow writes", {
        "response": invoke(True, False),
        "received": received(1),
        "tslv": norm(tslv(side.redis_index, product_id, sn)),
        "function_logs": norm(side.sql("function_logs")),
    })
    # the device data synchronization: the online device goes offline and the platform
    # publishes the empty info request
    step("synchronization publishes info", {
        "response": side.client.get(
            f"/iot/device/synchronization/{sn}", headers=side.headers()
        ).json(),
        "received": received(1),
        "counters": settled_counters(side.redis_index),
    })
    # the webhooks of an external broker run the same platform publishes here; the endpoints
    # answer ResponseEntity(None, OK) — an empty 200 body, so no .json() on them
    webhook = {"X-FastBee-Webhook-Token": TOKENS["FASTBEE_MQTT_WEBHOOK_TOKEN"]}

    def posted(path: str, body: dict) -> dict:
        response = side.client.post(path, json=body, headers=side.headers() | webhook)
        return {"status": response.status_code, "body": response.text or None}

    step("webhook connected publishes status and shadow", {
        "response": posted("/iot/tool/mqtt/webhook", {
            "action": "client_connected", "clientid": f"S&{sn}&{product_id}&1",
            "ipaddress": "9.9.9.9:1000",
        }),
        "received": received(2),
        "counters": settled_counters(side.redis_index),
    })
    step("webhook subscribed publishes the shadow property", {
        "response": posted("/iot/tool/mqtt/webhookv5", {
            "event": "session.subscribed", "clientid": f"S&{sn}&{product_id}&1",
        }),
        "received": received(1),
        "counters": settled_counters(side.redis_index),
    })
    step("webhook disconnected publishes status and the empty clears", {
        "response": posted("/iot/tool/mqtt/webhook", {
            "action": "client_disconnected", "clientid": f"S&{sn}&{product_id}&1",
        }),
        "received": received(3),
        "counters": settled_counters(side.redis_index),
    })

    # the uplink: the property post with two real models of the product, the values into the
    # TSLV cache, the history rows, the front-end bridge push
    def post(suffix: str, payload: str) -> bool:
        return observer.publish(device_topic + suffix, payload, 1)

    step("property post writes the values", {
        "pubacked": post("/property/post", '[{"id":"temperature","value":"30.5"},{"id":"humidity","value":"60"}]'),
        "received": received(1),
        "tslv": norm(tslv(side.redis_index, product_id, sn)),
        "uplink_logs": norm(side.sql("uplink_logs")),
        "counters": settled_counters(side.redis_index),
    })
    step("property post with an unknown model id", {
        "pubacked": post("/property/post", '[{"id":"no-such-model","value":"1"}]'),
        "received": received(1),
        "tslv": norm(tslv(side.redis_index, product_id, sn)),
        "uplink_logs": norm(side.sql("uplink_logs")),
        "counters": settled_counters(side.redis_index),
    })
    step("property post with an unparseable payload", {
        "pubacked": post("/property/post", "oops"),
        "tslv": norm(tslv(side.redis_index, product_id, sn)),
        "uplink_logs": norm(side.sql("uplink_logs")),
        "counters": settled_counters(side.redis_index),
    })
    step("property simulate post writes too", {
        "pubacked": post("/property/simulate/post", '[{"id":"temperature","value":"31"}]'),
        "received": received(1),
        "tslv": norm(tslv(side.redis_index, product_id, sn)),
        "uplink_logs": norm(side.sql("uplink_logs")),
        "counters": settled_counters(side.redis_index),
    })

    # the uplink classes the embedded broker only routes: event, info and ntp reach the
    # subscribers and nothing is persisted
    step("event post routed only", {
        "pubacked": post("/event/post", '[{"id":"exception","value":"1"}]'),
        "received": received(1),
        "uplink_logs": norm(side.sql("uplink_logs")),
        "counters": settled_counters(side.redis_index),
    })
    step("info post routed only", {
        # an array payload: the seed's Groovy script throws on everything that is not a JSON
        # object, and the message then reaches the parse unchanged on both sides
        "pubacked": post("/info/post", '[{"id":"firmwareVersion","value":"1.0"}]'),
        "received": received(1),
        "counters": settled_counters(side.redis_index),
    })
    step("ntp post routed only", {
        "pubacked": post("/ntp/post", '[{"id":"deviceSendTime","value":"123"}]'),
        "received": received(1),
        "counters": settled_counters(side.redis_index),
    })
    # the simulate get topic: only the ack and the uplink queue, no fanout, no counters
    step("simulate get topic skips fanout and counters", {
        "pubacked": post("/property/get/simulate", '[{"id":"temperature","value":"1"}]'),
        "received": received(0, wait=1.5),
        "counters": settled_counters(side.redis_index),
    })
    step("uplink state after the routed posts", {
        "tslv": norm(tslv(side.redis_index, product_id, sn)),
        "uplink_logs": norm(side.sql("uplink_logs")),
        "devices": without_drawn_names(side.sql("devices"), seed_ids),
    })
    observer.disconnect()
    # the DISCONNECT's offline processing lands a moment after the packet: it writes the event
    # row and the session's address into the device row, as Java does
    time.sleep(1.0)

    side.record["snapshot_devices"] = without_drawn_names(norm(snapshot_devices["devices"]), seed_ids)
    side.record["final"] = norm(snapshot(side, seed_ids))


# ---------------------------------------------------------------- the two against each other


def online_issues(oracle: dict, candidate: dict) -> list[str]:
    """The online list: the same members; a member's score is when it came online, seconds into
    the side's own run, so the two sides' values are a moment apart, not equal."""
    if set(oracle) != set(candidate):
        return [
            f"members differ: only oracle {sorted(set(oracle) - set(candidate))}, "
            f"only candidate {sorted(set(candidate) - set(oracle))}"
        ]
    return [
        f"{key}: online at {oracle[key]}s vs {candidate[key]}s into the run"
        for key in oracle
        if abs(oracle[key] - candidate[key]) > 15
    ]


def step_issues(oracle, candidate) -> list[str]:
    issues = []
    if isinstance(oracle, dict) and isinstance(candidate, dict) and "online" in oracle and "online" in candidate:
        issues += [f"online.{text}" for text in online_issues(oracle["online"], candidate["online"])]
        oracle, candidate = {**oracle, "online": None}, {**candidate, "online": None}
    return issues + diff_json(norm(oracle), norm(candidate))


def snapshot_issues(oracle: dict, candidate: dict, seed_ids: set) -> list[str]:
    issues = diff_json(without_drawn_names(norm(oracle["devices"]), seed_ids),
                       without_drawn_names(norm(candidate["devices"]), seed_ids))
    issues += diff_json(norm(oracle["event_logs"]), norm(candidate["event_logs"]), "event_logs")
    issues += diff_json(norm(oracle["device_logs"]), norm(candidate["device_logs"]), "device_logs")
    issues += online_issues(oracle["online"], candidate["online"])
    issues += diff_json(oracle["counters"], candidate["counters"], "counters")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-restore", action="store_true", help="the databases are already at the seed")
    args = parser.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    if not args.no_restore:
        for _base, redis_index, database, _broker, _ws in SIDES.values():
            harness.reset_state(database, redis_index, harness.HARNESS_REDIS[1])

    sides = {
        name: Side(name, base, redis_index, database, broker, ws)
        for name, (base, redis_index, database, broker, ws) in SIDES.items()
    }
    for side in sides.values():
        # a connection that ended without a DISCONNECT is never removed from the broker's map
        # (as in Java): sessions an earlier run left behind would answer as differences (the
        # oracle wrote an extra "offline" row at the device's first connect once).  Only the
        # platform's own server-<millis> client may be there; the endpoint needs pageNum.
        left = side.client.get(
            "/iot/mqtt/clients",
            params={"serverCode": "MQTT", "pageSize": 200, "pageNum": 1},
            headers=side.headers(),
        ).json()
        if left.get("code") != 200:
            print(f"{side.name}: could not read the broker's session map: {left}")
            return 2
        stale = sorted(
            row["clientId"] for row in left.get("data") or [] if not re.fullmatch(r"server-\d+", row["clientId"])
        )
        if stale:
            print(
                f"{side.name}: session(s) of an earlier run are still in the broker's session map: {stale}; "
                "restart both instances (bash tools/oracle.sh stop; tools/oracle.sh start; "
                "bash tools/candidate.sh restart) before this journey"
            )
            return 2

    for side in sides.values():
        # the seed schedules deviceJob.syncDeviceStatus every minute: on the oracle it would fire
        # at an arbitrary moment of the run and change counters and statuses (its firing is the
        # scheduler unit); paused on both sides for the run, as an administrator would pause it
        paused = side.client.put(
            "/monitor/job/changeStatus", json={"jobId": 6, "status": "1"}, headers=side.headers()
        ).json()
        if paused.get("code") != 200:
            print(f"{side.name}: could not pause the minute job: {paused}")
            return 2

    for table in ("products", "devices"):
        if norm(sides["oracle"].sql(table)) != norm(sides["candidate"].sql(table)):
            print(f"the seed differs between the two databases on {table}")
            return 1
    seed_ids = {row["device_id"] for row in norm(sides["oracle"].sql("devices"))}

    problems: list[str] = []
    for side in sides.values():
        try:
            run(side, seed_ids)
        finally:
            side.cleanup()
        (OUT / f"{side.name}.json").write_text(json.dumps(side.record, ensure_ascii=False, indent=1), encoding="utf-8")

    oracle, candidate = sides["oracle"], sides["candidate"]
    names = [s["name"] for s in oracle.record["steps"]]
    if names != [s["name"] for s in candidate.record["steps"]]:
        sys.exit(f"the two sides did not run the same steps: {names}")

    problems = 0
    for o, c in zip(oracle.record["steps"], candidate.record["steps"]):
        issues = step_issues(o["result"], c["result"])
        problems += len(issues)
        print(f"{'DIFF' if issues else 'ok  '} {o['name']:44s}")
        for issue in issues[:8]:
            print("      ", issue)
    for label, o, c, judge in (
        ("final snapshot", oracle.record["final"], candidate.record["final"], snapshot_issues),
    ):
        issues = judge(o, c, seed_ids)
        problems += len(issues)
        print(f"{'DIFF' if issues else 'ok  '} {label}")
        for issue in issues[:12]:
            print("      ", issue)
    issues = diff_json(oracle.record["snapshot_devices"], candidate.record["snapshot_devices"], "devices")
    problems += len(issues)
    print(f"{'DIFF' if issues else 'ok  '} devices snapshot before the disconnect")
    for issue in issues[:8]:
        print("      ", issue)

    for o, c in zip(oracle.record["steps"], candidate.record["steps"]):
        if abs(o.get("seconds", 0) - c.get("seconds", 0)) > 2:
            print(f"timing {o['name']:44s} oracle {o.get('seconds')}s, candidate {c.get('seconds')}s")
    for side in sides.values():
        for note in side.record["notes"]:
            print(f"note[{side.name}]", json.dumps(note, ensure_ascii=False)[:600])

    print("differences:", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
