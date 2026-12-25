#!/usr/bin/env python3
"""The SIP signaling journey on both backends: a fake GB28181 device (tools/gb_device.py) talks
UDP to each backend with SIP enabled and every datagram, row and MQTT frame is compared.

What the journey does on each side (the seed restored, the instance started with SIP enabled —
sip.ip overridden to 127.0.0.1, the SIP port named in messages 5061; the candidate binds
FASTBEE_SIP_LISTEN_PORT 5062 on this machine):

  U  an unknown device (no iot_device row, the yml default config): REGISTER -> 401 challenge,
     wrong password -> 403, correct -> 200 (Date, Contact, Expires), then the sip_device row is
     inserted and the device is "未找到" (no channels, no onRegister); a second REGISTER with
     Expires: 0 -> 200 and nothing written; a MESSAGE Keepalive -> 200 and the platform's Catalog
     query (answered 200 by the device).
  A   a device of product 88 (iot_device 140, a sip_device row and channel 84 in the seed) whose
     product has no sip_config: REGISTER is ignored; POST /sip/sipconfig creates the product's
     config; REGISTER no auth -> 401, wrong password -> 403, digest -> 200, then the platform's
     DeviceInfo query, Catalog query and SUBSCRIBE arrive (answered 200 by the device).
  A   sends the DeviceInfo response -> 200, sip_device row filled, iot_device 140 updated and
     the info frame published on /88/{sn}/info/post; the Catalog response -> 200 and the channel
     rows (two cameras and a civil code, its status forced to 1); a Keepalive -> 200, the row's
     last_connect_time and the platform's Catalog query; an Alarm -> no answer, the event frame
     on /88/{sn}/event/post.
  A   MESSAGE errors: no body -> 400 "content is null", an unknown root -> 415, malformed XML ->
     400 (the parser's text masked: known deviation), a Notify CmdType without a handler or a
     DeviceControl answer -> nothing; a MESSAGE from an unknown device -> 404.
  A   sends INVITE (100 Trying, then the 200 fails for want of a Contact header: nothing else),
     ACK (no answer), BYE and CANCEL (481), SUBSCRIBE, OPTIONS, INFO (no answer), NOTIFY (481
     Subscription does not exist).
  HTTP  /sip/ptz: ptz UP/STOP, direction, scale -> the DeviceControl MESSAGE on the wire (the
     device answers 200), a bad Direct -> 500, an unknown device -> false; then the device/channel
     lists.  The Catalog of A has four Chinese-named cameras only, so /sip/device/listchannel/A
     is the channel tree in the pinyin order Collator(Locale.CHINA) gives (the port's Collator
     is compared with the JDK's); a civil code channel added afterwards makes the same endpoint
     answer 500 with the mapper's BindingException (parent_id is not a ParamMap name).

Masked: the device's ephemeral port (placeholder <port>), the 401 nonce, the Date header, the
platform's Call-ID/branch/SN draws, the To tag a responseAck mints (milliseconds), the port and
host address in rows and frames, and the times.  The XML parser's message in the malformed-body
400 is masked too (ElementTree's text is not Xerces's; recorded as a known deviation in
docs/plan.md).

Usage (from the fastapi/ project dir; the journey restarts both backends itself with SIP on):
    uv run python tools/sip_signal_journey.py
    uv run python tools/sip_signal_journey.py --no-restart   # both already started on the seed, SIP on

The exit status is 1 when anything differs.  Both sides' records are kept under
.run/sip-signal-journey/.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402
import pymysql  # noqa: E402
from broker_journey import SIDES, Side, db_rows, diff_json, jsonable, norm  # noqa: E402
from gb_device import ALARM, DEVICE_INFO, FakeDevice, header, param, split_message  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / ".run/sip-signal-journey"

DEVICE_A = "11010200001320000001"  # iot_device 140, product 88, sip_device 19, channel 84
DEVICE_U = "14000000001320000001"  # no row anywhere: the yml default config
DEVICE_X = "14000000001320000002"  # no row anywhere, never registered
CHANNEL_A = "34020000001320000001"
SIP_PORTS = {"oracle": 5061, "candidate": 5062}

SIPCONFIG_BODY = {
    "productId": 88,
    "productName": "摄像头",
    "enabled": 1,
    "isdefault": 1,
    "seniorsdp": 0,
    "domain": "3402000000",
    "serverSipid": "34020000002000000001",
    "password": "12345678",
    "ip": "127.0.0.1",
    "port": 5061,
}

DATE_HEADER = re.compile(r"Date: \d{4}-\d{2}-\d{2}T[\d:.]+")
NONCE = re.compile(r'nonce="[0-9a-f]{32}"')
CALLID = re.compile(r"Call-ID: [0-9a-f]{32}@127\.0\.0\.1")
BRANCH = re.compile(r"branch=z9hG4bK-[0-9a-f]{2,6}-[0-9a-f]{32}")
SN_TAG = re.compile(r"<SN>\d+</SN>")
TO_MILLIS = re.compile(r"(?m)^(To: [^\n]*;tag=)\d{13}\b")
XML_ERROR = re.compile(r"(?m)^SIP/2\.0 400 Error on line \d+ of document .*$")


def mask_text(text: str, ports: list[int], *, payload: bool = False) -> str:
    """A datagram or payload without what each run draws: the device's port, the nonce, the
    date, the platform's Call-ID / branch / SN, the millisecond To tag, the XML parser's text."""
    text = text.replace("\r\n", "\n")
    text = DATE_HEADER.sub("Date: <date>", text)
    text = NONCE.sub('nonce="<nonce>"', text)
    text = CALLID.sub("Call-ID: <callid>@127.0.0.1", text)
    text = BRANCH.sub("branch=z9hG4bK-<sig>-<id>", text)
    text = SN_TAG.sub("<SN><sn></SN>", text)
    text = TO_MILLIS.sub(r"\1<ms>", text)
    text = XML_ERROR.sub("SIP/2.0 400 <xml parse error>", text)
    for port in ports:
        text = text.replace(f":{port}", ":<port>").replace(f"rport={port}", "rport=<port>")
        if payload:
            text = re.sub(rf'"port":\s*{port}\b', '"port": <port>', text)
    return text


def mask_value(value, ports: list[int]):
    """A JSON response the way the steps compare it: times masked, drawn ports masked."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in ("port", "localPort") and (
                (isinstance(item, int) and not isinstance(item, bool) and item in ports)
                or (isinstance(item, str) and item.isdigit() and int(item) in ports)
            ):
                out[key] = "<port>"
            else:
                out[key] = mask_value(item, ports)
        return out
    if isinstance(value, list):
        return [mask_value(item, ports) for item in value]
    if isinstance(value, str):
        return mask_text(norm(value), ports, payload=True)
    return norm(value)


def mask_rows(rows, ports: list[int]):
    out = []
    for row in jsonable(rows):
        row = norm(row)
        for key, value in list(row.items()):
            if isinstance(value, str):
                row[key] = mask_text(value, ports, payload=True)
            elif isinstance(value, int) and not isinstance(value, bool) and value in ports and key in ("port", "local_port"):
                row[key] = "<port>"
        out.append(row)
    return out


def dump(database: str, ports: list[int]) -> dict:
    return {
        "sip_config": mask_rows(db_rows_raw(database, "SELECT * FROM sip_config ORDER BY id"), ports),
        "sip_device": mask_rows(db_rows_raw(database, "SELECT * FROM sip_device ORDER BY device_id"), ports),
        "sip_device_channel": mask_rows(
            db_rows_raw(database, "SELECT * FROM sip_device_channel ORDER BY id"), ports
        ),
        "iot_device": mask_rows(
            db_rows_raw(
                database,
                "SELECT * FROM iot_device WHERE serial_number IN "
                f"('{DEVICE_A}', '{DEVICE_U}', '{DEVICE_X}') ORDER BY device_id",
            ),
            ports,
        ),
    }


def db_rows_raw(database: str, sql: str) -> list:
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql)
            return list(cursor.fetchall())
    finally:
        connection.close()


def redis_sip_keys(redis_db: int) -> dict:
    import redis

    client = redis.Redis(host="localhost", port=harness.HARNESS_REDIS[1], db=redis_db)
    try:
        out = {}
        for raw in client.keys("sip:*"):
            key = raw.decode()
            value = client.get(raw)
            if key == "sip:config":
                out[key] = json.loads(value)
            else:
                out[key] = value.decode() if value is not None else None
        return out
    finally:
        client.close()


def restart_instances() -> None:
    """Both instances fresh on the seed's rows with SIP enabled: the databases are restored
    before the start (a started SIP server syncs sip_config with the yml's address, and that
    sync must come after the restore), the Redis indexes are flushed after it."""
    tools = Path(__file__).resolve().parent
    print("stopping both instances ...")
    subprocess.run(["bash", str(tools / "oracle.sh"), "stop"], check=True, capture_output=True)
    subprocess.run(["bash", str(tools / "candidate.sh"), "stop"], check=True, capture_output=True)
    for _base, redis_index, database, _broker, _ws in SIDES.values():
        harness.reset_state(database, redis_index, harness.HARNESS_REDIS[1])
    print("restarting the oracle (SIP enabled) ...")
    env = {**os.environ, "ORACLE_SIP_ENABLED": "true"}
    start = subprocess.Popen(
        ["bash", str(tools / "oracle.sh"), "start"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    start.wait()
    subprocess.run(["bash", str(tools / "oracle.sh"), "wait"], check=True)
    print("restarting the candidate (SIP enabled) ...")
    env = {**os.environ, "CANDIDATE_SIP_ENABLED": "true"}
    subprocess.run(["bash", str(tools / "candidate.sh"), "restart"], check=True, capture_output=True, env=env)
    subprocess.run(["bash", str(tools / "candidate.sh"), "wait"], check=True)
    # no flush after the start: with SIP enabled the start caches the default sip config and
    # provisions the ZLM hook token in Redis on both backends (the oracle's
    # ApplicationReadyEvent listener runs after its "Started" line, the candidate's before its
    # "Application startup complete"); the journey compares what both left behind.


# ---------------------------------------------------------------- one side


def run(side: Side, sip_port: int) -> None:
    side.t0 = time.time()
    side.clock = time.monotonic()
    record = side.record
    ports: list[int] = []

    def step(name: str, got) -> None:
        now = time.monotonic()
        record["steps"].append({"name": name, "result": got, "seconds": round(now - side.clock, 2)})
        side.clock = now

    def call(method: str, path: str, body=None) -> dict:
        response = side.client.request(method, path, json=body, headers=side.headers())
        try:
            parsed = response.json()
        except ValueError:
            parsed = None
        return {
            "status": response.status_code,
            "json": mask_value(jsonable(parsed), ports) if parsed is not None else None,
            "text": None if parsed is not None else mask_text(response.text[:300], ports),
        }

    def collect(device: FakeDevice, seconds: float = 1.0) -> list[str]:
        """What arrived on the device's socket in the time, raw (CRLF line ends)."""
        return device.drain(seconds)

    def shown(texts: list[str], *, payload: bool = False) -> list[str]:
        return [mask_text(text, ports, payload=payload) for text in texts]

    def say(device: FakeDevice, texts: list[str]) -> None:
        """Answer 200 to every platform request of the list (as a device does)."""
        for text in texts:
            if text.startswith(("MESSAGE ", "SUBSCRIBE ", "INVITE ", "BYE ", "INFO ", "NOTIFY ")):
                device.answer(text)

    # ---------------------------------------------------------------- the MQTT observer
    product = db_rows(side.database, "SELECT mqtt_account, mqtt_password FROM iot_product WHERE product_id = 88")[0]
    observer = side.mqtt(f"S&{DEVICE_A}&88&1")
    step("mqtt connect", observer.connect(str(product["mqtt_account"]), str(product["mqtt_password"])))
    step("mqtt subscribe info", observer.subscribe(f"/88/{DEVICE_A}/info/post", 1))
    step("mqtt subscribe event", observer.subscribe(f"/88/{DEVICE_A}/event/post", 1))

    # ---------------------------------------------------------------- U: the default config
    u = FakeDevice(("127.0.0.1", sip_port), DEVICE_U)
    ports.append(u.port)
    u.register()
    raw = collect(u, 0.8)
    step("U register no auth -> 401", shown(raw))
    nonce = param(header(split_message(raw[0].encode("gb2312")), "WWW-Authenticate"), "nonce") if raw else None
    u.register(nonce=nonce, password="wrong-password")
    step("U register wrong password -> 403", shown(collect(u, 0.8)))
    u.register(nonce=nonce)
    step("U register default config -> 200", shown(collect(u, 0.8)))
    u.register(expires=0, nonce=nonce)
    step("U register expires 0 -> 200", shown(collect(u, 0.8)))
    step("U rows", mask_rows(
        db_rows_raw(side.database, f"SELECT * FROM sip_device WHERE device_sip_id = '{DEVICE_U}' ORDER BY device_id"),
        ports,
    ))
    # a Keepalive from U: its row exists now; the yml default config answers the Catalog query
    u.request("MESSAGE", f"<Notify><CmdType>Keepalive</CmdType><SN>1</SN><DeviceID>{DEVICE_U}</DeviceID><Status>OK</Status></Notify>")
    raw = collect(u, 1.2)
    say(u, raw)
    step("U keepalive -> 200 and Catalog query", shown(raw))

    # ---------------------------------------------------------------- A: product 88
    a = FakeDevice(("127.0.0.1", sip_port), DEVICE_A)
    ports.append(a.port)
    a.register()
    step("A register without config -> ignored", shown(collect(a, 0.8)))
    step("sipconfig list GET", call("GET", "/sip/sipconfig/list"))
    step("sipconfig create", call("POST", "/sip/sipconfig", SIPCONFIG_BODY))
    step("sipconfig by product", call("GET", "/sip/sipconfig/88/1"))
    a.register()
    raw = collect(a, 0.8)
    step("A register no auth -> 401", shown(raw))
    nonce_a = param(header(split_message(raw[0].encode("gb2312")), "WWW-Authenticate"), "nonce") if raw else None
    a.register(nonce=nonce_a, password="wrong-password")
    step("A register wrong password -> 403", shown(collect(a, 0.8)))
    a.register(nonce=nonce_a)
    raw = collect(a, 1.5)
    say(a, raw)
    step("A register -> 200 and the three platform requests", shown(raw))
    step("A register rows", mask_rows(
        db_rows_raw(side.database, f"SELECT * FROM sip_device WHERE device_sip_id IN ('{DEVICE_A}', '{DEVICE_U}') ORDER BY device_id"),
        ports,
    ))

    # the DeviceInfo answer: fills the row and publishes the info frame
    a.respond(DEVICE_INFO)
    step("A DeviceInfo response -> 200", shown(collect(a, 1.2)))
    step("info frame", [norm(mask_text(m["payload"], ports, payload=True)) for m in observer.wait_messages(1, 4.0)])

    # the Catalog answer: four cameras with Chinese names (no civil code channel yet: the tree
    # of such a catalog is the device's channels sorted by Collator(Locale.CHINA), pinyin order)
    body = (
        '<?xml version="1.0" encoding="GB2312"?>\n<Response>\n<CmdType>Catalog</CmdType>\n<SN>321</SN>\n'
        f"<DeviceID>{DEVICE_A}</DeviceID>\n<SumNum>4</SumNum>\n<DeviceList Num=\"4\">\n"
        "<Item><DeviceID>34020000001320000001</DeviceID><Name>北门摄像机</Name><Status>ON</Status></Item>\n"
        "<Item><DeviceID>34020000001320000002</DeviceID><Name>东门摄像机</Name><Status>ON</Status></Item>\n"
        "<Item><DeviceID>34020000001320000003</DeviceID><Name>西门摄像机</Name><Status>OFF</Status></Item>\n"
        "<Item><DeviceID>34020000001320000004</DeviceID><Name>南门摄像机</Name><Status>ON</Status></Item>\n"
        "</DeviceList>\n</Response>"
    )
    a.request("MESSAGE", body)
    step("A Catalog response -> 200", shown(collect(a, 1.2)))
    step("A channel rows", mask_rows(
        db_rows_raw(
            side.database,
            f"SELECT * FROM sip_device_channel WHERE device_sip_id = '{DEVICE_A}' ORDER BY channel_sip_id",
        ),
        ports,
    ))

    # a Keepalive: last_connect_time and a Catalog query
    a.request("MESSAGE", f"<Notify><CmdType>Keepalive</CmdType><SN>2</SN><DeviceID>{DEVICE_A}</DeviceID><Status>OK</Status></Notify>")
    raw = collect(a, 1.2)
    say(a, raw)
    step("A keepalive -> 200 and Catalog query", shown(raw))

    # an Alarm: published as the device's event, not answered
    a.request("MESSAGE", ALARM.format(sn=5088, device=DEVICE_A))
    step("A alarm -> no answer", shown(collect(a, 1.0)))
    messages = observer.wait_messages(2, 3.0)
    step("event frame", [norm(mask_text(m["payload"], ports, payload=True)) for m in messages if m["topic"].endswith("/event/post")])

    # a Notify whose CmdType has no handler: dropped without an answer
    a.request("MESSAGE", f"<Notify><CmdType>MediaStatus</CmdType><SN>3</SN><DeviceID>{DEVICE_A}</DeviceID></Notify>")
    step("A MediaStatus notify -> no answer", shown(collect(a, 0.6)))

    # ---------------------------------------------------------------- MESSAGE errors
    a.request("MESSAGE", "", content_type=None)
    step("message no body -> 400", shown(collect(a, 0.8)))
    a.request("MESSAGE", "<Control><CmdType>DeviceConfig</CmdType></Control>")
    step("message unknown root -> 415", shown(collect(a, 0.8)))
    a.request("MESSAGE", "<Notify><CmdType>Keepalive")
    step("message malformed -> 400", shown(collect(a, 0.8)))
    a.request("MESSAGE", "<Notify><CmdType>Nobody</CmdType></Notify>")
    step("message unknown CmdType -> nothing", shown(collect(a, 0.6)))
    a.request("MESSAGE", "<Response><CmdType>DeviceControl</CmdType></Response>")
    step("message DeviceControl answer -> nothing", shown(collect(a, 0.6)))
    x = FakeDevice(("127.0.0.1", sip_port), DEVICE_X)
    ports.append(x.port)
    x.request("MESSAGE", f"<Notify><CmdType>Keepalive</CmdType><SN>4</SN><DeviceID>{DEVICE_X}</DeviceID></Notify>")
    step("message unknown device -> 404", shown(collect(x, 0.8)))
    x.close()

    # ---------------------------------------------------------------- requests the device makes
    for label, method, branch, body, cseq in (
        ("INVITE", "INVITE", "z9hG4bKjourneyInvite", "v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\ns=Play\r\n", 1),
        ("ACK", "ACK", "z9hG4bKjourneyAck", "", 1),
        ("BYE", "BYE", "z9hG4bKjourneyBye", "", 2),
        ("CANCEL", "CANCEL", "z9hG4bKjourneyCancel", "", 2),
        ("SUBSCRIBE", "SUBSCRIBE", "z9hG4bKjourneySubscribe", "", 1),
        ("OPTIONS", "OPTIONS", "z9hG4bKjourneyOptions", "", 1),
        ("NOTIFY", "NOTIFY", "z9hG4bKjourneyNotify", "", 1),
        ("INFO", "INFO", "z9hG4bKjourneyInfo", "", 1),
    ):
        lines = [
            f"{method} sip:34020000002000000001@127.0.0.1:5061 SIP/2.0",
            f"Via: SIP/2.0/UDP 127.0.0.1:{a.port};rport;branch={branch}",
            f"From: <sip:{DEVICE_A}@3402000000>;tag=journeydev1",
            "To: <sip:34020000002000000001@3402000000>",
            "Call-ID: 77889900112233445566778899001122",
            f"CSeq: {cseq} {method}",
            f"Contact: <sip:{DEVICE_A}@127.0.0.1:{a.port}>",
            "Max-Forwards: 70",
        ]
        if body:
            lines.append("Content-Type: APPLICATION/SDP")
        lines.append(f"Content-Length: {len(body)}")
        a.send("\n".join(lines) + ("\n\n" + body if body else ""))
        step(f"device {label}", shown(collect(a, 0.9)))

    # ---------------------------------------------------------------- PTZ over HTTP
    for label, method, path, body in (
        ("ptz UP/5", "POST", f"/sip/ptz/ptz/{DEVICE_A}/{CHANNEL_A}/UP/5", None),
        ("ptz STOP", "POST", f"/sip/ptz/ptz/{DEVICE_A}/{CHANNEL_A}/STOP", None),
        ("ptz direction", "POST", f"/sip/ptz/direction/{DEVICE_A}/{CHANNEL_A}", {"leftRight": 1, "upDown": 0, "moveSpeed": 3}),
        ("ptz scale", "POST", f"/sip/ptz/scale/{DEVICE_A}/{CHANNEL_A}", {"inOut": 1, "scaleSpeed": 4}),
        ("ptz bad direct", "POST", f"/sip/ptz/ptz/{DEVICE_A}/{CHANNEL_A}/NOPE/5", None),
        ("ptz unknown device", "POST", f"/sip/ptz/ptz/{DEVICE_X}/{CHANNEL_A}/UP/5", None),
    ):
        answer = call(method, path, body)
        raw = collect(a, 1.0)
        say(a, raw)
        step(f"{label} -> {answer['status']} {json.dumps(answer['json'], ensure_ascii=False)}", shown(raw))

    # ---------------------------------------------------------------- the lists over HTTP
    step("device list", call("GET", "/sip/device/list", None))
    step("channel list", call("GET", "/sip/channel/list", None))
    # the channel tree: BaseTree.compareTo sorts the names with Collator(Locale.CHINA) (pinyin)
    step("Chinese channel tree", call("GET", f"/sip/device/listchannel/{DEVICE_A}"))

    # a civil code channel (six characters) makes the tree query read parent_id in OGNL, which
    # the mapper's ParamMap does not hold: the Java BindingException (500)
    civil = (
        '<?xml version="1.0" encoding="GB2312"?>\n<Response>\n<CmdType>Catalog</CmdType>\n<SN>322</SN>\n'
        f"<DeviceID>{DEVICE_A}</DeviceID>\n<Num>1</Num>\n<DeviceList Num=\"1\">\n"
        "<Item><DeviceID>440300</DeviceID><Name>南山区</Name></Item>\n"
        "</DeviceList>\n</Response>"
    )
    a.request("MESSAGE", civil)
    step("A Catalog response (civil code) -> 200", shown(collect(a, 1.2)))
    step("A civil channel row", mask_rows(
        db_rows_raw(
            side.database,
            f"SELECT * FROM sip_device_channel WHERE device_sip_id = '{DEVICE_A}' AND channel_sip_id = '440300'",
        ),
        ports,
    ))
    step("device channel list -> BindingException", call("GET", f"/sip/device/listchannel/{DEVICE_A}"))

    # ---------------------------------------------------------------- the end state
    record["db"] = dump(side.database, ports)
    record["redis"] = redis_sip_keys(side.redis_index)
    a.close()
    u.close()
    observer.disconnect()


# ---------------------------------------------------------------- the report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--no-restart", action="store_true", help="both instances are already started on the seed with SIP enabled"
    )
    args = parser.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    if not args.no_restart:
        restart_instances()
    records = {}
    for name, (base, redis_index, database, broker, ws) in SIDES.items():
        side = Side(name, base, redis_index, database, broker, ws)
        run(side, SIP_PORTS[name])
        side.cleanup()
        records[name] = side.record
        (OUT / f"{name}.json").write_text(
            json.dumps(side.record, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"{name}: {len(side.record['steps'])} steps")
    names = [[step["name"] for step in records[side]["steps"]] for side in ("oracle", "candidate")]
    if names[0] != names[1]:
        sys.exit(f"the two sides did not run the same steps: {names}")
    problems = 0
    for left, right in zip(records["oracle"]["steps"], records["candidate"]["steps"]):
        issues = diff_json(left["result"], right["result"])
        print(f"{'DIFF' if issues else 'ok  '} {left['name']}")
        for issue in issues[:8]:
            print("      ", issue[:400])
        problems += len(issues)
    for label, key in (("database rows", "db"),):
        issues = diff_json(records["oracle"].get(key, {}), records["candidate"].get(key, {}))
        print(f"{'DIFF' if issues else 'ok  '} {label}")
        for issue in issues[:12]:
            print("      ", issue[:300])
        problems += len(issues)
    oracle_redis, candidate_redis = records["oracle"].get("redis", {}), records["candidate"].get("redis", {})
    issues = []
    if sorted(oracle_redis) != sorted(candidate_redis):
        issues.append(f"keys {sorted(oracle_redis)} != {sorted(candidate_redis)}")
    for key in sorted(set(oracle_redis) & set(candidate_redis)):
        left, right = oracle_redis[key], candidate_redis[key]
        if key == "sip:config":
            left, right = norm(left), norm(right)
            if left.get("@type") != right.get("@type"):
                issues.append(f"sip:config @type {left.get('@type')} != {right.get('@type')}")
            left.pop("@type", None)
            right.pop("@type", None)
        elif key.startswith("sip:media:"):  # the hook token is a UUID, drawn on each side
            left, right = "<token>", "<token>"
        if left != right:
            issues.append(f"{key}: {str(left)[:200]!r} != {str(right)[:200]!r}")
    print(f"{'DIFF' if issues else 'ok  '} redis keys")
    for issue in issues[:8]:
        print("      ", issue)
    problems += len(issues)
    print(f"\n{'MATCH' if not problems else 'DIFF'}: {problems} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
