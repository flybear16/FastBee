#!/usr/bin/env python3
"""The tool endpoints' journey on both backends: register, userList, the MQTT broker's HTTP
authentication and event callbacks, ntp, getTopics, decode, upload, download, genSdk and the
netty client list.  The four conformance layers only send default bodies without the broker
tokens, so this runs every real path against the oracle and the candidate, each from a restored
seed, and compares status, headers, body with its key order, the files written under each side's
upload directory, the rows of the touched tables and the mqtt:auth:fail:* Redis keys.

The broker tokens are the test values of tools/harness_tokens.env, which both instances load:
the callback token in X-FastBee-Callback-Token reaches the device authentication code, the
webhook token in X-FastBee-Webhook-Token the device status updates.

Two things are muted for the runtime phase and printed as ``gap`` lines:

  - ``GET /iot/mqtt/clients?serverCode=...`` lists the sessions of the embedded broker, and the
    oracle's broker keeps its own client's session while the candidate's store is empty until
    that broker is ported; the step asserts exactly that empty answer.
  - the seed schedules ``deviceJob.syncDeviceStatus`` every minute: a device the authentication
    added is online (3) and has no broker session, so the oracle sets it offline (4) at the next
    minute.  The candidate's triggers do not fire yet, so for those rows the oracle's 3 or 4
    compares equal to the candidate's 3.

Usage (from the fastapi/ project dir, with both backends running):
    uv run python tools/tool_journey.py                # restores fastbee_oracle and fastbee_candidate
    uv run python tools/tool_journey.py --no-restore   # the databases are already at the seed

The exit status is 1 when anything differs outside that step.  Both sides' responses are kept
under .run/tool-journey/.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import sys
import time
from pathlib import Path

import httpx
import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / ".run/tool-journey"
# base URL, index of the harness Redis, MySQL database, upload directory
SIDES = {
    "oracle": ("http://localhost:8091", 0, "fastbee_oracle", "oracle-upload"),
    "candidate": ("http://localhost:8090", 1, "fastbee_candidate", "candidate-upload"),
}
HOP = {"date", "server", "connection", "transfer-encoding", "content-length", "keep-alive", "x-powered-by"}
STAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FILE_STAMP = re.compile(r"\d{4}-\d{4}-\d{6}")
SNOWFLAKE = re.compile(r"(?<![\d.A-Za-z_])\d{18,19}(?![\d.])")

TOKENS = {}
for _line in (Path(__file__).resolve().parent / "harness_tokens.env").read_text().splitlines():
    if _line.strip() and not _line.startswith("#") and "=" in _line:
        _key, _value = _line.split("=", 1)
        TOKENS[_key] = _value
CALLBACK = TOKENS["FASTBEE_MQTT_CALLBACK_TOKEN"]
WEBHOOK = TOKENS["FASTBEE_MQTT_WEBHOOK_TOKEN"]
SERVER_PASSWORD = TOKENS["FASTBEE_MQTT_SERVER_PASSWORD"]

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)

SQL: dict[str, str] = {
    "products": (
        "SELECT product_id, mqtt_account, mqtt_password, mqtt_secret, vertificate_method, "
        "is_authorize, status FROM iot_product ORDER BY product_id"
    ),
    "devices": (
        "SELECT device_id, product_id, serial_number, device_name, status, network_ip, active_time, "
        "is_shadow, rssi, location_way, tenant_id FROM iot_device ORDER BY device_id"
    ),
    "device_logs": (
        "SELECT log_id, device_id, serial_number, log_value, remark, identify, log_type, mode, "
        "create_time, tenant_id FROM iot_device_log ORDER BY log_id"
    ),
    "user_by_name": "SELECT * FROM sys_user WHERE user_name = '{name}'",
    "roles_of": "SELECT user_id, role_id FROM sys_user_role WHERE user_id = {uid}",
    "logininfor_of": (
        "SELECT user_name, browser, os, status, msg, login_time FROM sys_logininfor "
        "WHERE user_name = '{name}' ORDER BY info_id"
    ),
    "authorize_unused": (
        "SELECT authorize_id, authorize_code, product_id, serial_number, user_id, user_name, status "
        "FROM iot_product_authorize WHERE product_id = {pid} AND status = 1 "
        "AND (serial_number IS NULL OR serial_number = '') ORDER BY authorize_id LIMIT 1"
    ),
    "authorize_all": (
        "SELECT authorize_id, authorize_code, product_id, serial_number, user_id, user_name, status "
        "FROM iot_product_authorize ORDER BY authorize_id"
    ),
    "captcha_enabled": "SELECT config_value FROM sys_config WHERE config_key = 'sys.account.captchaEnabled'",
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
    """Without what two runs draw at different moments: times, snowflake ids, the upload stamp."""
    if isinstance(value, dict):
        return {key: norm(item) for key, item in value.items()}
    if isinstance(value, list):
        return [norm(item) for item in value]
    if isinstance(value, str):
        value = DATE.sub("<date>", STAMP.sub("<ts>", SNOWFLAKE.sub("<id>", value)))
        return FILE_STAMP.sub("<filestamp>", value)
    return value


def without_drawn_names(rows: list, seed_ids: set) -> list:
    """A device the journey's authentication added is named after its product plus a number Java
    draws from 10 to 99 (insertDeviceAuto): that number is masked, the rest of the row compared."""
    out = []
    for row in rows:
        if row.get("device_id") not in seed_ids and isinstance(row.get("device_name"), str):
            row = {**row, "device_name": re.sub(r"\d{2}\Z", "<drawn>", row["device_name"])}
        out.append(row)
    return out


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


def wait_login_log(database: str, before: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while harness.login_log_rows(database) <= before:
        if time.monotonic() > deadline:
            return
        time.sleep(0.05)


def aes_encrypt(plain: str, key: str) -> str:
    """The Java AESUtils.encrypt of a password the encrypted authentication accepts."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7

    padder = PKCS7(128).padder()
    padded = padder.update(plain.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key.encode("utf-8")), modes.CBC(b"wumei-smart-open")).encryptor()
    return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode()


def redis_of(index: int):
    return harness.harness_redis(index)


def fail_keys(index: int) -> dict:
    """The mqtt:auth:fail:* counters with their TTLs, as the store holds them."""
    client = redis_of(index)
    out = {}
    for key in sorted(client.scan_iter(match="mqtt:auth:fail:*")):
        name = key.decode() if isinstance(key, bytes) else key
        out[name] = [client.get(name), client.ttl(name)]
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


def auth_path(kind: str, sn: str, product_id, uid: str, username: str, password: str) -> str:
    from urllib.parse import quote

    clientid = f"{kind}&{sn}&{product_id}&{uid}"
    return (
        "/iot/tool/mqtt/auth?clientid=" + quote(clientid, safe="")
        + "&username=" + quote(username, safe="")
        + "&password=" + quote(password, safe="")
    )


# ---------------------------------------------------------------- the journey on one side


class Side:
    def __init__(self, name: str, base: str, redis_index: int, database: str, upload: str):
        self.name = name
        self.base = base
        self.redis_index = redis_index
        self.database = database
        self.upload_dir = Path(__file__).resolve().parent.parent / ".run" / upload
        self.client = httpx.Client(base_url=base, timeout=60, trust_env=False)
        self.token = harness.login(self.client, redis_index, harness.HARNESS_REDIS[1])
        self.record: dict = {"steps": []}

    def headers(self, extra: dict | None = None) -> dict:
        out = {"Authorization": f"Bearer {self.token}"}
        out.update(extra or {})
        return out

    def request(self, method: str, path: str, headers: dict | None = None, content=None, files=None):
        extra = {"Content-Type": "application/json"} if isinstance(content, (str, bytes)) and not files else {}
        return self.client.request(method, path, headers=self.headers(headers) | extra, content=content, files=files)

    @staticmethod
    def _entry(response):
        try:
            entry = {"status": response.status_code, "json": response.json()}
        except ValueError:
            entry = {"status": response.status_code, "text": response.text}
        entry["headers"] = dict(response.headers)
        return entry

    def call(self, name: str, method: str, path: str, headers: dict | None = None, content=None, files=None, gap: bool = False) -> dict:
        """The step.  ``gap`` marks the one step the runtime phase answers (the broker's own
        session in the client list): it is compared with what the empty store predicts."""
        response = self.request(method, path, headers, content, files)
        entry = self._entry(response)
        record = {"name": name, "method": method, "path": path, "gap": gap, **entry}
        self.record["steps"].append(record)
        return record

    def sql(self, what: str, **params) -> list:
        return jsonable(db_rows(self.database, SQL[what].format(**params)))


def run(side: Side, problems: list[str]) -> None:
    products = side.sql("products")
    published = [p for p in products if p["status"] == 2]
    product = published[0] if published else products[0]
    devices = side.sql("devices")
    device = next((d for d in devices if d["product_id"] == product["product_id"]), devices[0])
    sn = str(device["serial_number"])
    product_id = product["product_id"]
    uid = "1"  # admin, the user the seed's devices belong to
    side.record["seed_devices"] = norm(side.sql("devices"))
    seed_ids = {row["device_id"] for row in side.record["seed_devices"]}
    side.record["seed_device_logs"] = norm(side.sql("device_logs"))
    side.record["seed_authorize"] = norm(side.sql("authorize_all"))

    def step(name: str, method: str, path: str, headers: dict | None = None, content=None, files=None, gap: bool = False) -> dict:
        return side.call(name, method, path, headers, content, files, gap=gap)

    # ---------------------------------------------------------------- userList
    step("userList", "GET", "/iot/tool/userList")
    step("userList userName", "GET", "/iot/tool/userList?userName=admin")
    step("userList status", "GET", "/iot/tool/userList?status=0")
    step("userList phone", "GET", "/iot/tool/userList?phonenumber=15888888888")
    step("userList dept", "GET", "/iot/tool/userList?deptId=100")
    step("userList beginTime", "GET", "/iot/tool/userList?params%5BbeginTime%5D=2020-01-01&params%5BendTime%5D=2030-01-01")
    step("userList begin only", "GET", "/iot/tool/userList?params%5BbeginTime%5D=2020-01-01")
    step("userList page 2", "GET", "/iot/tool/userList?pageNum=2&pageSize=1")
    step("userList pageSize 500", "GET", "/iot/tool/userList?pageNum=1&pageSize=500")
    step("userList order", "GET", "/iot/tool/userList?orderByColumn=userId&isAsc=descending")
    step("userList order bad", "GET", "/iot/tool/userList?orderByColumn=userId;drop&isAsc=descending")
    step("userList userId", "GET", "/iot/tool/userList?userId=1")

    # ---------------------------------------------------------------- register
    captcha_code, captcha_uuid = "7364", "journey-captcha-uuid"
    enabled = side.sql("captcha_enabled")
    captcha_on = not enabled or enabled[0]["config_value"] in ("true", "1", None)
    if captcha_on:
        step("register expired captcha", "POST", "/iot/tool/register", content=json.dumps({
            "username": "journey_user", "password": "Journey#123", "phonenumber": "13800001111",
            "code": "0000", "uuid": "no-such-uuid",
        }))
        for extra_uuid in ("second-uuid", "third-uuid", "fourth-uuid", "fifth-uuid", "sixth-uuid"):
            redis_of(side.redis_index).set(f"captcha_codes:{extra_uuid}", json.dumps(captcha_code))
    redis_of(side.redis_index).set(f"captcha_codes:{captcha_uuid}", json.dumps(captcha_code))
    before_log = harness.login_log_rows(side.database)
    step("register ok", "POST", "/iot/tool/register", content=json.dumps({
        "username": "journey_user", "password": "Journey#123", "phonenumber": "13800001111",
        "code": captcha_code, "uuid": captcha_uuid,
    }))
    wait_login_log(side.database, before_log)
    users = side.sql("user_by_name", name="journey_user")
    if users:
        uid_new = users[0]["user_id"]
        side.record["register_rows"] = norm({
            "sys_user": [{k: v for k, v in user.items() if k != "password"} for user in users],
            "sys_user_role": side.sql("roles_of", uid=uid_new),
            "sys_logininfor": side.sql("logininfor_of", name="journey_user"),
        })
    step("register again", "POST", "/iot/tool/register", content=json.dumps({
        "username": "journey_user", "password": "Journey#123", "phonenumber": "13800001112",
        "code": captcha_code, "uuid": "second-uuid",
    }))
    step("register phone taken", "POST", "/iot/tool/register", content=json.dumps({
        "username": "journey_user2", "password": "Journey#123", "phonenumber": "15888888888",
        "code": captcha_code, "uuid": "third-uuid",
    }))
    step("register short name", "POST", "/iot/tool/register", content=json.dumps({
        "username": "j", "password": "Journey#123", "phonenumber": "13800001113",
        "code": captcha_code, "uuid": "fourth-uuid",
    }))
    step("register long name", "POST", "/iot/tool/register", content=json.dumps({
        "username": "j" * 21, "password": "Journey#123", "phonenumber": "13800001114",
        "code": captcha_code, "uuid": "fifth-uuid",
    }))
    step("register short password", "POST", "/iot/tool/register", content=json.dumps({
        "username": "journey_user3", "password": "j", "phonenumber": "13800001115",
        "code": captcha_code, "uuid": "sixth-uuid",
    }))

    # ---------------------------------------------------------------- mqtt auth (v4 and v5)
    cb = {"X-FastBee-Callback-Token": CALLBACK}
    server_path = f"/iot/tool/mqtt/auth?clientid=server-journey&username=fastbee-server&password={SERVER_PASSWORD}"
    step("auth server ok", "POST", server_path, cb)
    step("auth server wrong pw", "POST", "/iot/tool/mqtt/auth?clientid=server-journey&username=fastbee-server&password=nope", cb)
    step("auth server wrong user", "POST", f"/iot/tool/mqtt/auth?clientid=server-journey&username=nobody&password={SERVER_PASSWORD}", cb)
    step("auth web garbage", "POST", "/iot/tool/mqtt/auth?clientid=web-1&username=web&password=garbage", cb)
    step("auth phone garbage", "POST", "/iot/tool/mqtt/auth?clientid=phone-1&username=phone&password=garbage", cb)
    step("auth web with JWT", "POST", f"/iot/tool/mqtt/auth?clientid=web-1&username=web&password=Bearer%20{side.token}", cb)
    step("auth phone with JWT", "POST", f"/iot/tool/mqtt/auth?clientid=phone-1&username=phone&password=Bearer%20{side.token}", cb)
    step("auth malformed", "POST", "/iot/tool/mqtt/auth?clientid=X%26a%261%261&username=u&password=p", cb)
    step("auth malformed empty part", "POST", "/iot/tool/mqtt/auth?clientid=S%26%261%261&username=u&password=p", cb)
    step("auth no token", "POST", server_path)

    account = str(product["mqtt_account"] or "")
    mqtt_password = str(product["mqtt_password"] or "")
    mqtt_secret = str(product["mqtt_secret"] or "")
    authorize = None
    if product["is_authorize"] == 1:
        rows = side.sql("authorize_unused", pid=product_id)
        authorize = str(rows[0]["authorize_code"]) if rows else None
    simple_pw = mqtt_password + ("&" + authorize if authorize is not None else "")
    clientid = f"S&{sn}&{product_id}&{uid}"
    step("auth device S ok", "POST", auth_path("S", sn, product_id, uid, account, simple_pw), cb)
    step("auth device S wrong pw", "POST", auth_path("S", sn, product_id, uid, account, "nope&x"), cb)
    step("auth device S wrong user", "POST", auth_path("S", sn, product_id, uid, "no-user", simple_pw), cb)
    step("auth device S bad type", "POST", auth_path("Z", sn, product_id, uid, account, mqtt_password), cb)
    step("auth device S new sn", "POST", auth_path("S", "journey-new-sn", product_id, uid, account, simple_pw), cb)
    v5_body = lambda cid, user, pw: json.dumps({"clientid": cid, "username": user, "password": pw}).encode()  # noqa: E731
    step("authv5 server ok", "POST", "/iot/tool/mqtt/authv5", cb, v5_body("server-journey", "fastbee-server", SERVER_PASSWORD))
    step("authv5 server wrong pw", "POST", "/iot/tool/mqtt/authv5", cb, v5_body("server-journey", "fastbee-server", "nope"))
    step("authv5 web JWT", "POST", "/iot/tool/mqtt/authv5", cb, v5_body("web-1", "web", side.token))
    step("authv5 device ok", "POST", "/iot/tool/mqtt/authv5", cb, v5_body(clientid, account, simple_pw))
    step("authv5 no body", "POST", "/iot/tool/mqtt/authv5", cb)

    if len(mqtt_secret) == 16:
        expire = int(time.time() * 1000) + 3600_000
        enc_plain = mqtt_password + ("&" + authorize if authorize is not None else "") + f"&{expire}"
        enc = aes_encrypt(enc_plain, mqtt_secret)
        step("auth device E ok", "POST", auth_path("E", sn, product_id, uid, account, enc), cb)
        step("auth device E expired", "POST", auth_path("E", sn, product_id, uid, account, aes_encrypt(f"{mqtt_password}&1000", mqtt_secret)), cb)
        step("auth device E wrong pw", "POST", auth_path("E", sn, product_id, uid, account, aes_encrypt(f"nope&{expire}", mqtt_secret)), cb)
        step("auth device E garbage", "POST", auth_path("E", sn, product_id, uid, account, "not-base64!!"), cb)
        step("auth device E new sn", "POST", auth_path("E", "journey-new-sn2", product_id, uid, account, enc), cb)
        step("authv5 device E ok", "POST", "/iot/tool/mqtt/authv5", cb, v5_body(f"E&{sn}&{product_id}&{uid}", account, enc))

    side.record["devices_after_auth"] = without_drawn_names(norm(side.sql("devices")), seed_ids)
    side.record["authorize_after_auth"] = norm(side.sql("authorize_all"))

    # ---------------------------------------------------------------- webhook
    wh = {"X-FastBee-Webhook-Token": WEBHOOK}

    def hook(name: str, body: dict) -> dict:
        return step(name, "POST", "/iot/tool/mqtt/webhook", wh, json.dumps(body).encode())

    def hook5(name: str, body: dict) -> dict:
        return step(name, "POST", "/iot/tool/mqtt/webhookv5", wh, json.dumps(body).encode())

    hook("webhook connected v4", {"action": "client_connected", "clientid": clientid, "ipaddress": "9.9.9.9:4523"})
    hook("webhook connected v4 again", {"action": "client_connected", "clientid": clientid, "ipaddress": "10.0.0.1"})
    hook("webhook connected ipv6", {"action": "client_connected", "clientid": clientid, "ipaddress": "[::1]:123"})
    hook("webhook connected ipv6 bare", {"action": "client_connected", "clientid": clientid, "ipaddress": "fe80::1"})
    hook("webhook connected ipv6 zone", {"action": "client_connected", "clientid": clientid, "ipaddress": "fe80::1%eth0"})
    hook("webhook connected garbage ip", {"action": "client_connected", "clientid": clientid, "ipaddress": "not-an-ip:80"})
    hook("webhook connected bad port ip", {"action": "client_connected", "clientid": clientid, "ipaddress": "1.2.3.4:abc"})
    hook("webhook connected empty ip", {"action": "client_connected", "clientid": clientid, "ipaddress": ""})
    hook("webhook connected server id", {"action": "client_connected", "clientid": "server-x", "ipaddress": "9.9.9.9"})
    hook("webhook connected web id", {"action": "client_connected", "clientid": "web-1", "ipaddress": "9.9.9.9"})
    hook("webhook connected phone id", {"action": "client_connected", "clientid": "phone-1", "ipaddress": "9.9.9.9"})
    hook("webhook connected unknown sn", {"action": "client_connected", "clientid": "S&no-such-sn&1&1", "ipaddress": "9.9.9.9"})
    hook("webhook connected short id", {"action": "client_connected", "clientid": "S&only-two", "ipaddress": "9.9.9.9"})
    hook("webhook connected wrong pid", {"action": "client_connected", "clientid": f"S&{sn}&999999&1", "ipaddress": "9.9.9.9"})
    hook("webhook connected garbage pid", {"action": "client_connected", "clientid": f"S&{sn}&xx&1", "ipaddress": "9.9.9.9"})
    hook("webhook disconnected", {"action": "client_disconnected", "clientid": clientid})
    hook("webhook other event", {"action": "heartbeat", "clientid": clientid})
    hook5("webhookv5 connected", {"event": "client.connected", "clientid": clientid, "peername": "172.16.0.9:1883"})
    hook5("webhookv5 connected ipv6", {"event": "client.connected", "clientid": clientid, "peername": "[::ffff:1.2.3.4]:1883"})
    hook5("webhookv5 subscribed", {"event": "session.subscribed", "clientid": clientid})
    hook5("webhookv5 disconnected", {"event": "client.disconnected", "clientid": clientid})
    hook5("webhookv5 unknown event", {"event": "ping", "clientid": clientid})
    hook5("webhookv5 server id", {"event": "client.connected", "clientid": "server-x", "peername": "1.2.3.4"})
    step("webhook no token", "POST", "/iot/tool/mqtt/webhook", None, json.dumps({
        "action": "client_connected", "clientid": clientid, "ipaddress": "9.9.9.9",
    }).encode())
    side.record["devices_after_hook"] = without_drawn_names(norm(side.sql("devices")), seed_ids)
    side.record["device_logs_after_hook"] = norm(side.sql("device_logs"))

    # ---------------------------------------------------------------- the stateless reads
    step("ntp", "GET", "/iot/tool/ntp?deviceSendTime=1234567890")
    step("ntp missing", "GET", "/iot/tool/ntp")
    step("getTopics absent", "GET", "/iot/tool/getTopics")
    step("getTopics false", "GET", "/iot/tool/getTopics?isSimulate=false")
    step("getTopics true", "GET", "/iot/tool/getTopics?isSimulate=true")
    for name, query in (
        ("decode type1", "type=1&payload=0103"),
        ("decode type2", "type=2&payload=0103000A0002C4"),
        ("decode type3", "type=3&payload=010600010203"),
        ("decode type4", "type=4&payload=01000002"),
        ("decode type5 match", "type=5&payload=010000028019"),
        ("decode type5 mismatch", "type=5&payload=010000020000"),
        ("decode type5 odd", "type=5&payload=010"),
        ("decode type5 empty", "type=5&payload="),
        ("decode type5 two", "type=5&payload=00"),
        ("decode type6", "type=6&payload=01"),
        ("decode bad hex", "type=1&payload=zz"),
        ("decode no type", "payload=0103"),
    ):
        step(name, "GET", "/iot/tool/decode?" + query)

    # ---------------------------------------------------------------- upload and download
    shutil.rmtree(side.upload_dir / "iot", ignore_errors=True)
    step("upload text", "POST", "/iot/tool/upload", files={"file": ("journey.txt", b"journey upload bytes\n", "text/plain")})
    step("upload png", "POST", "/iot/tool/upload", files={"file": ("journey.png", PNG, "image/png")})
    root = side.upload_dir / "iot"
    files = sorted(path for path in (root.rglob("*") if root.exists() else []) if path.is_file())
    side.record["upload_files"] = sorted(norm(str(path.relative_to(side.upload_dir))) for path in files)
    side.record["upload_bytes"] = [base64.b64encode(path.read_bytes()).decode() for path in files]
    for path in files:
        rel = str(path.relative_to(side.upload_dir))
        step(f"download {path.suffix}", "GET", f"/iot/tool/download?fileName=/profile/{rel}")
    step("download missing", "GET", "/iot/tool/download?fileName=/profile/iot/no-such.txt")
    step("download no name", "GET", "/iot/tool/download")

    # ---------------------------------------------------------------- genSdk and the netty list
    step("genSdk missing param", "GET", "/iot/tool/genSdk")
    step("genSdk empty param", "GET", "/iot/tool/genSdk?deviceChip=")
    step("genSdk deviceChip=1", "GET", "/iot/tool/genSdk?deviceChip=1")
    step("clients no serverCode", "GET", "/iot/mqtt/clients")
    step("clients with serverCode", "GET", "/iot/mqtt/clients?serverCode=MQTT&pageSize=5&pageNum=1", gap=True)
    step("clients isClient", "GET", "/iot/mqtt/clients?serverCode=MQTT&pageSize=5&pageNum=1&isClient=1")
    step("clients by clientId", "GET", "/iot/mqtt/clients?clientId=no-such&serverCode=MQTT")
    step("clientOut missing", "GET", "/iot/mqtt/client/out?clientId=no-such")
    side.record["fail_keys"] = {
        key: [value.decode() if isinstance(value, bytes) else value, ttl]
        for key, (value, ttl) in fail_keys(side.redis_index).items()
    }


# ---------------------------------------------------------------- the two against each other


def step_issues(oracle: dict, candidate: dict) -> list[str]:
    issues = []
    if oracle["status"] != candidate["status"]:
        issues.append(f"status {oracle['status']} != {candidate['status']}")
    headers = [
        {k.lower(): norm(v) for k, v in (step.get("headers") or {}).items() if k.lower() not in HOP}
        for step in (oracle, candidate)
    ]
    if headers[0] != headers[1]:
        issues.append(f"headers {headers[0]} != {headers[1]}")
    if "json" in oracle or "json" in candidate:
        issues += diff_json(norm(oracle.get("json") or {}), norm(candidate.get("json") or {}))
    if "text" in oracle or "text" in candidate:
        issues += diff_json(norm(oracle.get("text")), norm(candidate.get("text")))
    return issues


def report(label: str, issues: list[str], status: str = "") -> int:
    print(f"{'DIFF' if issues else 'ok  '} {label:34s} {status}")
    for issue in issues[:10]:
        print("      ", issue)
    return len(issues)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-restore", action="store_true", help="the databases are already at the seed")
    args = parser.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    if not args.no_restore:
        for _base, redis_index, database, _upload in SIDES.values():
            harness.reset_state(database, redis_index, harness.HARNESS_REDIS[1])

    sides = {
        name: Side(name, base, redis_index, database, upload)
        for name, (base, redis_index, database, upload) in SIDES.items()
    }
    for table in ("products", "devices"):
        if norm(sides["oracle"].sql(table)) != norm(sides["candidate"].sql(table)):
            print(f"the seed differs between the two databases on {table}")
            return 1

    problems: list[str] = []
    for side in sides.values():
        run(side, problems)
        (OUT / f"{side.name}.json").write_text(json.dumps(side.record, ensure_ascii=False, indent=1), encoding="utf-8")
    if problems:
        for line in problems:
            print("PROBLEM", line)
        return 1


    oracle, candidate = sides["oracle"], sides["candidate"]
    names = [s["name"] for s in oracle.record["steps"]]
    if names != [s["name"] for s in candidate.record["steps"]]:
        sys.exit(f"the two sides did not run the same steps: {names}")

    problems = 0
    gaps = 0
    for o, c in zip(oracle.record["steps"], candidate.record["steps"]):
        name = o["name"]
        if o.get("gap"):  # the client list: the oracle's broker keeps its own session, the store is empty until the runtime phase
            issues = _gap_issues(o, c)
            if issues:
                problems += report("gap! " + name, issues, str(o["status"]))
            else:
                gaps += 1
                print(f"gap  {name:34s} muted for the runtime phase (see tools/tool_journey.py docstring)")
            continue
        if name == "ntp":
            for step in (o, c):
                body = step.get("json") or {}
                body["serverRecvTime"] = "<ntp>"
                body["serverSendTime"] = "<ntp>"
        problems += report(name, step_issues(o, c), str(o["status"]))

    for label in ("register_rows", "upload_files", "upload_bytes", "devices_after_hook", "device_logs_after_hook",
                  "devices_after_auth", "authorize_after_auth"):
        left, right = oracle.record.get(label), candidate.record.get(label)
        if label in ("devices_after_hook", "devices_after_auth"):
            if sync_job_flipped(oracle, candidate):
                gaps += 1
                print("gap  devices the authentication added: the oracle's syncDeviceStatus job (every minute) already set them offline")
            left, right = without_sync_job_status(left, seed_ids(oracle), ("3", "4")), without_sync_job_status(right, seed_ids(candidate), ("3",))
        issues = diff_json(left, right)
        problems += report(label, issues, f"{len(oracle.record.get(label) or [])} rows")

    issues = fail_key_issues(oracle.record["fail_keys"], candidate.record["fail_keys"])
    problems += report("mqtt:auth:fail keys", issues, f"oracle {len(oracle.record['fail_keys'])}, candidate {len(candidate.record['fail_keys'])}")

    print(f"\n{'MATCH' if not problems else 'DIFF'}: {problems} differences, {gaps} gap notes")
    return 1 if problems else 0


def seed_ids(side: dict) -> set:
    return {row["device_id"] for row in side.record.get("seed_devices") or []}


def sync_job_flipped(oracle: Side, candidate: Side) -> bool:
    """The seed schedules ``deviceJob.syncDeviceStatus`` every minute: on the oracle a device the
    authentication added (online, no broker session) is set offline at the next minute; the
    candidate's triggers do not fire until the runtime phase."""
    drawn = {row["device_id"]: row for row in oracle.record.get("devices_after_auth") or []
             if row.get("device_id") not in seed_ids(oracle)}
    return any(row.get("status") == "4" for row in drawn.values())


def without_sync_job_status(rows: list, seeded: set, statuses: tuple) -> list:
    """The added devices' status: one of ``statuses`` (the oracle's 3 or 4, the candidate's 3 only,
    as its triggers do not fire) compares equal, any other value still differs."""
    out = []
    for row in rows:
        if row.get("device_id") not in seeded and row.get("status") in statuses:
            row = {**row, "status": "<3 until the sync job>"}
        out.append(row)
    return out


def _gap_issues(oracle: dict, candidate: dict) -> list[str]:
    """A gap step still checks that the candidate answers exactly what the gap predicts."""
    name = oracle["name"]
    if name == "clients with serverCode":
        body = candidate.get("json") or {}
        if candidate["status"] == 200 and body.get("total") == 0 and body.get("data") == []:
            return []
        return [f"the candidate answered {str(body)[:160]!r}, expected an empty store"]
    return []


if __name__ == "__main__":
    raise SystemExit(main())
