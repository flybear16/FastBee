#!/usr/bin/env python3
"""The rule scripts' journey on both backends: the same rules run in the two languages — the
oracle keeps executing the seed's Groovy, the candidate executes Python (the owner's decision
standing in for LiteFlow's Groovy executor) — and every step compares what the rule pass changed:
the frames the observer device receives on /ws/service and /function/get, the TSLV value cache,
the iot_device_log rows, the message:* counters, the iot_function_log row of a service invocation,
the script rows themselves and the device:msg:{sn} cache getDeviceDetail writes.

The steps assert their own preconditions: an observer that was refused stops the run, a frame
that did not arrive is a failed step, and a "the script changed nothing" step is anchored on the
positive control of the step before it (the parse the rewritten topic skips) and on the failure
line each side's own log must carry.  The texts of the scripts differ by design (Groovy on the
oracle, Python on the candidate), so the script rows are compared without the text and each
side's text hash is noted instead.

Steps: the candidate's PUT replaces the seed script's text with the Python translation of the
Groovy rule; an object payload is converted by it on both sides (frame, TSLV, row, counters); an
array payload fails the rule on both sides (hutool's parseObj there, the translation's
list-without-keys here) and the message is processed unchanged; a script that sets the topic and
then raises rewrites the topic so the parse is skipped (the TSLV keeps the previous step's value —
the proof the rewrite happened); two enabled scripts in order append co2 then humidity (the second
sees the first's output; the seed no-ops on both sides for an array payload); a fourth script runs
while enabled and stops after PUT enable=0; an event-2 script rewrites what a service invocation
publishes (the frame on /function/get is the rewritten payload); device:msg:{sn} is written on
both sides with the same content.

Masked: the times, the snowflake ids, the message id of the invocation (norm's work).

Usage (from the fastapi/ project dir; the journey restarts both backends itself, because a
crashed client leaves its broker session in the session map and an earlier run's scripts live in
the databases until the restore):
    uv run python tools/script_journey.py               # restarts both, restores fastbee_oracle/candidate
    uv run python tools/script_journey.py --no-restart  # the instances are already freshly restarted

The exit status is 1 when anything differs.  Both sides' records are kept under
.run/script-journey/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402
import pymysql  # noqa: E402
from broker_journey import (  # noqa: E402
    SIDES,
    Side,
    db_rows,
    diff_json,
    jsonable,
    norm,
    settled_counters,
    tslv,
)
from job_journey import restart_instances  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / ".run/script-journey"

OBSERVER_SN = "D1ELV3A5TOJS"
OBSERVER_PRODUCT = 41
SEED_ID = "D1782337038486474752"
SEED_NAME = "消息转发规则"

# the candidate's log (stdout) and the oracle's rule and error logs, where each side's script
# failure shows
CANDIDATE_LOG = Path(__file__).resolve().parent.parent / ".run/candidate.log"
ORACLE_SCRIPT_LOG = Path(__file__).resolve().parent.parent / ".run/D:/logs/rule/script.log"
ORACLE_ERROR_LOG = Path(__file__).resolve().parent.parent / ".run/D:/logs/sys-error.log"

SCRIPTS_SQL = (
    "SELECT script_id, script_name, script_event, script_purpose, script_order, "
    "application_name, script_type, script_language, enable, product_id "
    "FROM iot_script ORDER BY script_id"
)
SCRIPT_TEXT_SQL = "SELECT script_id, script_data FROM iot_script WHERE script_name = %s"
SCRIPT_ID = re.compile(r"D\d{18,19}")  # the drawn snowflake id behind the seed's D prefix


def mask_script_ids(value):
    """norm's snowflake mask stops at the letter D before the digits: the script ids are
    masked here instead, and the rows are sorted by name (the ids sort differently per side)."""
    if isinstance(value, dict):
        return {key: mask_script_ids(item) for key, item in value.items()}
    if isinstance(value, list):
        return [mask_script_ids(item) for item in value]
    if isinstance(value, str):
        return SCRIPT_ID.sub("<scriptId>", value)
    return value
UPLINK_LOGS_SQL = (
    "SELECT log_id, device_id, device_name, serial_number, log_value, remark, identify, log_type, "
    "mode, is_monitor, model_name, user_id, user_name, tenant_id, tenant_name, create_by, create_time "
    "FROM iot_device_log ORDER BY log_id"
)
FUNCTION_LOGS_SQL = (
    "SELECT id, fun_type, fun_value, identify, serial_number, show_value, result_msg, result_code, "
    "message_id, model_name, create_time, mode, user_id FROM iot_function_log ORDER BY id"
)

# ---------------------------------------------------------------- the script texts

# the Python translation of the seed's Groovy rule (the candidate's seed text after the PUT)
SEED_PYTHON = """#消息转发规则
sysTopic = ''
sysPayload = ''

# 1. 获取主题和内容
name = msgContext.getTopic()
productId = msgContext.getProductId()
serialNumber = msgContext.getSerialNumber()
protocolCode = msgContext.getProtocolCode()
payload = msgContext.getPayload()
print('产品id/协议编号：' + str(productId) + ' / ' + str(protocolCode))

# 2. 转换为系统主题 /96/D1ELV3A5TOJS/property/post
sysTopic = '/' + str(productId) + '/' + str(serialNumber) + '/property/post'

if protocolCode == 'JSON':
    # 3. 内容格式转换
    newArray = []
    jsonObject = json.loads(payload)
    for key in jsonObject.keys():
        newObject = {}
        newObject['id'] = key
        newObject['value'] = jsonObject.getStr(key)
        newArray.append(newObject)
    sysPayload = json.dumps(newArray)
else:
    #其他协议处理
    pass

# 4.打印
print('新主题：' + sysTopic)
print('新内容：' + sysPayload)

# 5. 返回新的数据（必要）
msgContext.setTopic(sysTopic)
msgContext.setPayload(sysPayload)
"""

HALF_FAIL_GROOVY = (
    "//先改写主题，再让脚本失败\n"
    'msgContext.setTopic("/41/D1ELV3A5TOJS/event/post");\n'
    'JSONUtil.parseObj("oops");\n'
)
HALF_FAIL_PYTHON = (
    "#先改写主题，再让脚本失败\n"
    "msgContext.setTopic('/41/D1ELV3A5TOJS/event/post')\n"
    "json.loads('oops')\n"
)

APPEND_CO2_GROOVY = (
    "//追加一个co2项\n"
    "JSONArray array = JSONUtil.parseArray(msgContext.getPayload());\n"
    "JSONObject extra = new JSONObject();\n"
    'extra.put("id", "co2");\n'
    'extra.put("value", "666");\n'
    "array.add(extra);\n"
    "msgContext.setPayload(array.toString());\n"
)
APPEND_CO2_PYTHON = (
    "#追加一个co2项\n"
    "array = json.loads(msgContext.getPayload())\n"
    "extra = {}\n"
    "extra['id'] = 'co2'\n"
    "extra['value'] = '666'\n"
    "array.append(extra)\n"
    "msgContext.setPayload(json.dumps(array))\n"
)

APPEND_HUMIDITY_GROOVY = APPEND_CO2_GROOVY.replace("co2", "humidity").replace("666", "61")
APPEND_HUMIDITY_PYTHON = APPEND_CO2_PYTHON.replace("co2", "humidity").replace("666", "61")

APPEND_RESET_GROOVY = APPEND_CO2_GROOVY.replace("co2", "reset").replace("666", "1")
APPEND_RESET_PYTHON = APPEND_CO2_PYTHON.replace("co2", "reset").replace("666", "1")

REWRITE_GROOVY = (
    "//改写下发的载荷\n"
    'msgContext.setPayload("[{\\"id\\":\\"switch\\",\\"value\\":\\"script\\"}]");\n'
)
REWRITE_PYTHON = (
    "#改写下发的载荷\n"
    "msgContext.setPayload('[{\"id\":\"switch\",\"value\":\"script\"}]')\n"
)


def sha_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read(database: str, sql: str, params: tuple = ()) -> list:
    """A param'd query of the harness database (broker_journey's db_rows takes no parameters)."""
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        connection.close()


def script_rows(side: Side) -> list:
    rows = jsonable(db_rows(side.database, SCRIPTS_SQL))
    rows.sort(key=lambda row: str(row["script_name"]))
    return rows


def uplink_rows(side: Side) -> list:
    return jsonable(db_rows(side.database, UPLINK_LOGS_SQL))


def script_id_by_name(side: Side, name: str) -> str:
    rows = read(side.database, SCRIPT_TEXT_SQL, (name,))
    if not rows:
        raise SystemExit(f"{side.name}: no script row named {name}")
    return rows[0]["script_id"]


def script_text(side: Side, name: str) -> str:
    rows = read(side.database, SCRIPT_TEXT_SQL, (name,))
    return (rows[0]["script_data"] or "") if rows else ""


def log_gained(side: Side, marker: str, window: int = 12000) -> bool:
    """Whether the side's own log gained a line with the marker — the oracle writes its script
    trail into rule/script.log and its rule errors into sys-error.log, the candidate's logging
    goes to its stdout capture."""
    files = [ORACLE_SCRIPT_LOG, ORACLE_ERROR_LOG] if side.name == "oracle" else [CANDIDATE_LOG]
    for path in files:
        try:
            tail = path.read_bytes()[-window:].decode("utf-8", "replace")
        except OSError:
            continue
        if marker in tail:
            return True
    return False


def wait_for(predicate, timeout: float, what: str) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def raw_tslv_field(side: Side, field: str) -> str | None:
    client = harness.harness_redis(side.redis_index)
    raw = client.hget(f"TSLV:{OBSERVER_PRODUCT}_{OBSERVER_SN.upper()}", field)
    return raw.decode() if isinstance(raw, bytes) else raw


def tslv_item(ts: dict, field: str):
    """The ValueItem of a TSLV field: the hash stores the JSON text of the item's JSON text —
    the value decodes twice before it is the item's object (both sides store the same bytes)."""
    raw = ts.get(field)
    for _ in range(2):
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                break
        else:
            break
    return raw


def tslv_value_is(side: Side, field: str, value) -> bool:
    item = tslv_item({"f": raw_tslv_field(side, field)}, "f")
    return isinstance(item, dict) and item.get("value") == value


def tslv_with(side: Side, field: str, value, timeout: float = 6.0) -> dict:
    """The TSLV hash once the field's value carries what the parse wrote: the write lands on the
    broker's worker thread after the frame the parse pushes, so the read waits for it (a reading
    taken in between would fail a step that actually passed)."""
    wait_for(lambda: tslv_value_is(side, field, value), timeout, f"tslv {field} -> {value}")
    return norm(tslv(side.redis_index, OBSERVER_PRODUCT, OBSERVER_SN))


def tslv_without(side: Side, field: str, value, timeout: float = 3.0) -> dict:
    """The TSLV hash once the absence is stable: the value never lands, or lands inside the
    wait — a negative that the wait makes trustworthy."""
    wait_for(lambda: tslv_value_is(side, field, value), timeout, f"tslv {field} -/-> {value}")
    return norm(tslv(side.redis_index, OBSERVER_PRODUCT, OBSERVER_SN))


def tslv_holds(ts: dict, field: str, value) -> bool:
    item = tslv_item(ts, field)
    return isinstance(item, dict) and item.get("value") == value


def uplink_rows_settled(side: Side, before: int, timeout: float = 6.0) -> list:
    """The device log rows once the parse's insert has landed (or not, inside the wait)."""
    wait_for(lambda: len(uplink_rows(side)) > before, timeout, "the uplink row")
    return norm(uplink_rows(side))


def _wait_rows(side: Side, sql: str, before: int, timeout: float = 6.0) -> list:
    """A table's rows once the insert of the step has landed."""
    wait_for(lambda: len(db_rows(side.database, sql)) > before, timeout, "the row")
    return norm(db_rows(side.database, sql))


def uplink_rows_none(side: Side, before: int, timeout: float = 3.0) -> int:
    """The row delta once a late insert would have shown up: a waited-out negative."""
    wait_for(lambda: len(uplink_rows(side)) > before, timeout, "the uplink row")
    return len(uplink_rows(side)) - before


# ---------------------------------------------------------------- the run


def run(side: Side) -> None:
    side.t0 = time.time()
    side.clock = time.monotonic()
    product = db_rows(
        side.database,
        f"SELECT mqtt_account, mqtt_password FROM iot_product WHERE product_id = {OBSERVER_PRODUCT}",
    )[0]
    account, password = str(product["mqtt_account"]), str(product["mqtt_password"])
    device_topic = f"/{OBSERVER_PRODUCT}/{OBSERVER_SN}"

    def step(name: str, got) -> None:
        now = time.monotonic()
        side.record["steps"].append(
            {"name": name, "result": norm(jsonable(got)), "seconds": round(now - side.clock, 2)}
        )
        side.clock = now

    def assert_true(condition: bool, what: str) -> None:
        if not condition:
            raise SystemExit(f"{side.name}: precondition failed: {what}")

    def new_script(name: str, order: int, event: int, groovy: str, python: str) -> str:
        """POST /iot/script carries the text of the side's language (an insert without scriptData
        fails the validation on both sides) and answers toAjax, no id: the row is found again by
        its name."""
        text = python if side.name == "candidate" else groovy
        created = side.client.post(
            "/iot/script",
            json={
                "scriptName": name, "scriptData": text, "scriptLanguage": "groovy",
                "scriptType": "script", "scriptEvent": event, "scriptAction": 1,
                "scriptPurpose": 1, "scriptOrder": order, "enable": 1,
                "productId": OBSERVER_PRODUCT, "applicationName": "fastbee",
            },
            headers=side.headers(),
        ).json()
        assert_true(created.get("code") == 200, f"{name} was not created: {created}")
        script_id = script_id_by_name(side, name)
        stored = script_text(side, name)
        assert_true(stored == text, f"{name}'s stored text is not what was sent")
        side.note({name: sha_of(stored)})
        return script_id

    def item_ids(frame_payload: str) -> list:
        """The ids of the array the uplink processing received."""
        try:
            items = json.loads(frame_payload)
        except ValueError:
            return []
        if not isinstance(items, list):
            return []
        return [item.get("id") for item in items if isinstance(item, dict)]

    observer = side.mqtt(f"S&{OBSERVER_SN}&{OBSERVER_PRODUCT}&1")
    connack = observer.connect(account, password)
    if connack != 0:
        raise SystemExit(f"{side.name}: the observer was refused, CONNACK {connack}")
    seen = 0

    def received(count: int, wait: float = 6.0) -> list:
        nonlocal seen
        got = observer.wait_messages(seen + count, wait=wait)
        taken = got[seen:]
        seen += len(taken)
        return taken

    def post(payload: str) -> bool:
        return observer.publish(device_topic + "/property/post", payload, 1)

    subscriptions = {}
    for suffix in ("/ws/service", "/function/get", "/event/post"):
        subscriptions[suffix] = observer.subscribe(device_topic + suffix, 1)
    step("observer subscribes", subscriptions)

    # ------------------------------------------------- the script rows, before anything
    rows = script_rows(side)
    seed = next((row for row in rows if row["script_id"] == SEED_ID), None)
    assert_true(seed is not None, f"the seed script row {SEED_ID} is missing")
    assert_true(
        seed["enable"] == 1 and seed["script_event"] == 1 and seed["script_purpose"] == 1, str(seed)
    )
    side.note({"seed script text sha": sha_of(script_text(side, SEED_NAME))})
    step("script rows at the start", rows)

    # ------------------------------------------------- P1: the seed rule in the two languages
    if side.name == "candidate":
        # the seed's text becomes the Python translation of the Groovy rule; the oracle keeps
        # its Groovy text and runs the same rule in its own language
        edited = side.client.put(
            "/iot/script", json={"scriptId": SEED_ID, "scriptData": SEED_PYTHON}, headers=side.headers()
        ).json()
        assert_true(edited.get("code") == 200, f"the candidate's PUT of the translation failed: {edited}")
        side.note({"seed script text sha after the PUT": sha_of(script_text(side, SEED_NAME))})
    else:
        text = script_text(side, SEED_NAME)
        assert_true(text.lstrip().startswith("import cn.hutool.json.JSONArray"), "the oracle's seed text is no longer Groovy")
    step("script rows after the seed's text", script_rows(side))

    rows_seen = 0

    step("object payload is converted", {
        "pubacked": post('{"temperature":"28.5"}'),
        "received": received(1),
        "tslv": tslv_with(side, "temperature", "28.5"),
        "uplink_logs": uplink_rows_settled(side, rows_seen),
        "counters": settled_counters(side.redis_index),
    })
    got = side.record["steps"][-1]["result"]
    assert_true(got["received"], "no frame arrived for the converted payload")
    assert_true(
        "temperature" in got["received"][0]["payload"] and '"value":"28.5"' in got["received"][0]["payload"],
        f"the converted item is not what the rule makes of it: {got['received'][0]}",
    )
    assert_true(tslv_holds(got["tslv"], "temperature", "28.5"), "the TSLV temperature is missing")
    assert_true(
        got["uplink_logs"] and got["uplink_logs"][-1]["identify"] == "temperature"
        and got["uplink_logs"][-1]["log_value"] == "28.5",
        "the converted payload wrote no uplink row",
    )
    rows_seen = len(got["uplink_logs"])

    # ------------------------------------------------- P2: an array payload fails the rule
    step("array payload fails the rule and is processed", {
        "pubacked": post('[{"id":"temperature","value":"99"}]'),
        "received": received(1),
        "tslv": tslv_with(side, "temperature", "99"),
        "uplink_logs": uplink_rows_settled(side, rows_seen),
        "counters": settled_counters(side.redis_index),
    })
    got = side.record["steps"][-1]["result"]
    assert_true(got["received"], "no frame arrived for the array payload")
    assert_true('"value":"99"' in got["received"][0]["payload"], f"the array was not processed as itself: {got['received'][0]}")
    assert_true(tslv_holds(got["tslv"], "temperature", "99"), "the TSLV temperature did not become 99")
    rows_seen = len(got["uplink_logs"])

    # ------------------------------------------------- P3: a script that fails half-way
    fail_id = new_script("journey半途失败脚本", 2, 1, HALF_FAIL_GROOVY, HALF_FAIL_PYTHON)
    rows_before = script_rows(side)
    assert_true(any(row["script_id"] == fail_id and row["enable"] == 1 for row in rows_before), "the half-fail script row is not enabled")
    step("half-fail script created", rows_before)

    logs_before = rows_seen
    step("half-fail script rewrites the topic and skips the parse", {
        "pubacked": post('{"temperature":"40"}'),
        "received": received(0, wait=2.0),
        "tslv": tslv_without(side, "temperature", "40"),
        "uplink_rows": uplink_rows_none(side, logs_before),
        "counters": settled_counters(side.redis_index),
    })
    got = side.record["steps"][-1]["result"]
    # the positive control: the parse ran in the two steps above, here the rewritten topic
    # (/event/post) skips it — no frame, no row, and the TSLV keeps 99 (40 never lands); the
    # tslv_without and the row count were waited out, so the negatives are stable
    assert_true(int(got["counters"]["message:receive:total"] or 0) > 0, "the counters did not advance")
    assert_true(got["uplink_rows"] == 0, "the half-fail message was parsed after all")
    assert_true(tslv_holds(got["tslv"], "temperature", "99"), "the TSLV temperature changed: the rewrite did not happen")
    assert_true(log_gained(side, "规则脚本执行发生错误"), "the script failure is not in the side's log")
    deleted = side.client.delete(f"/iot/script/{fail_id}", headers=side.headers()).json()
    assert_true(deleted.get("code") == 200, f"the half-fail script was not deleted: {deleted}")
    rows_after = script_rows(side)
    assert_true(all(row["script_id"] != fail_id for row in rows_after), "the half-fail row survived the delete")
    step("half-fail script deleted", rows_after)

    # ------------------------------------------------- P4a: two enabled scripts in order
    co2_id = new_script("journey追加co2", 2, 1, APPEND_CO2_GROOVY, APPEND_CO2_PYTHON)
    humidity_id = new_script("journey追加湿度", 3, 1, APPEND_HUMIDITY_GROOVY, APPEND_HUMIDITY_PYTHON)
    step("two append scripts created", script_rows(side))

    step("the second append sees the first's output", {
        "pubacked": post('[{"id":"temperature","value":"30.5"}]'),
        "received": received(1),
        "tslv": tslv_with(side, "humidity", '"61"'),
        "uplink_logs": uplink_rows_settled(side, rows_seen),
        "counters": settled_counters(side.redis_index),
    })
    got = side.record["steps"][-1]["result"]
    assert_true(got["received"], "no frame arrived for the appended payload")
    ids = item_ids(got["received"][0]["payload"])
    assert_true(ids == ["temperature", "co2", "humidity"], f"the appended items are wrong: {ids}")
    assert_true(tslv_holds(got["tslv"], "co2", "666"), "the co2 value is missing from the TSLV")
    assert_true(tslv_holds(got["tslv"], "humidity", "61"), "the humidity value is missing from the TSLV")
    assert_true(
        [row["identify"] for row in got["uplink_logs"][-3:]] == ["temperature", "co2", "humidity"],
        "the three rows did not land in order",
    )
    rows_seen = len(got["uplink_logs"])

    # ------------------------------------------------- P4b: a fourth script, then disabled
    reset_id = new_script("journey追加reset", 4, 1, APPEND_RESET_GROOVY, APPEND_RESET_PYTHON)

    step("the enabled fourth script appends too", {
        "pubacked": post('[{"id":"temperature","value":"31"}]'),
        "received": received(1),
        "tslv": tslv_with(side, "reset", "1"),
        "counters": settled_counters(side.redis_index),
    })
    got = side.record["steps"][-1]["result"]
    assert_true(got["received"], "no frame arrived for the fourth script's run")
    ids = item_ids(got["received"][0]["payload"])
    assert_true(ids == ["temperature", "co2", "humidity", "reset"], f"the fourth script did not run: {ids}")

    disabled = side.client.put(
        "/iot/script", json={"scriptId": reset_id, "enable": 0}, headers=side.headers()
    ).json()
    assert_true(disabled.get("code") == 200, f"the reset script was not disabled: {disabled}")
    step("the fourth script disabled", script_rows(side))

    step("the disabled fourth script does not run", {
        "pubacked": post('[{"id":"temperature","value":"32"}]'),
        "received": received(1),
        "tslv": tslv_with(side, "temperature", "32"),
        "counters": settled_counters(side.redis_index),
    })
    got = side.record["steps"][-1]["result"]
    assert_true(got["received"], "no frame arrived for the disabled step")
    ids = item_ids(got["received"][0]["payload"])
    assert_true(ids == ["temperature", "co2", "humidity"], f"a disabled script ran: {ids}")
    assert_true(tslv_holds(got["tslv"], "temperature", "32"), "the TSLV temperature did not become 32")

    # ------------------------------------------------- P4c: the event-2 rewrite of an invocation
    rewrite_id = new_script("journey改写下发", 1, 2, REWRITE_GROOVY, REWRITE_PYTHON)
    step("event-2 script created", script_rows(side))

    function_logs_before = len(db_rows(side.database, FUNCTION_LOGS_SQL))
    step("event-2 script rewrites the invocation", {
        "response": side.client.post(
            "/iot/runtime/service/invoke",
            json={
                "serialNumber": OBSERVER_SN, "productId": OBSERVER_PRODUCT, "identifier": "switch",
                "remoteCommand": {"switch": True}, "type": 2, "isShadow": False,
            },
            headers=side.headers(),
        ).json(),
        "received": received(1),
        "counters": settled_counters(side.redis_index),
        "function_logs": norm(_wait_rows(side, FUNCTION_LOGS_SQL, function_logs_before)),
    })
    got = side.record["steps"][-1]["result"]
    assert_true(got["received"], "no frame arrived for the invocation")
    frame = got["received"][0]
    assert_true(frame["topic"] == device_topic + "/function/get", f"the rewrite landed on the wrong topic: {frame}")
    assert_true(frame["payload"] == '[{"id":"switch","value":"script"}]', f"the invocation payload was not rewritten: {frame['payload']}")
    assert_true(got["function_logs"] and got["function_logs"][-1]["identify"] == "switch", "the invocation wrote no function log")

    # ------------------------------------------------- P5: the device:msg cache
    client = harness.harness_redis(side.redis_index)
    raw = client.get(f"device:msg:{OBSERVER_SN}")
    assert_true(raw is not None, f"device:msg:{OBSERVER_SN} was not written")
    device_msg = raw.decode() if isinstance(raw, bytes) else raw
    for _ in range(2):  # the cache stores the JSON of the JSON text, the same double encoding
        if isinstance(device_msg, str):
            try:
                device_msg = json.loads(device_msg)
            except ValueError:
                break
        else:
            break
    assert_true(isinstance(device_msg, dict), f"device:msg did not decode to the ProductCode: {device_msg!r}")
    assert_true(device_msg.get("productId") == OBSERVER_PRODUCT, f"the cached product is wrong: {device_msg}")
    assert_true(device_msg.get("protocolCode") == "JSON", f"the cached protocol is wrong: {device_msg}")
    assert_true(device_msg.get("userId") == 1 and device_msg.get("tenantId") == 1, f"the cached owner is wrong: {device_msg}")
    step("device:msg cache written", {"device:msg": device_msg})

    observer.disconnect()
    time.sleep(1.0)
    side.record["final"] = {
        "devices": norm(jsonable(db_rows(side.database, "SELECT device_id, product_id, serial_number, device_name, status, is_shadow, rssi FROM iot_device ORDER BY device_id"))),
        "counters": settled_counters(side.redis_index),
    }
    side.note({"created script ids": [fail_id, co2_id, humidity_id, reset_id, rewrite_id]})


# ---------------------------------------------------------------- the two against each other


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-restart", action="store_true", help="the instances are already freshly restarted")
    args = parser.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    if not args.no_restart:
        restart_instances()  # the seed is restored under the stopped instances
    else:
        for _base, redis_index, database, _broker, _ws in SIDES.values():
            harness.reset_state(database, redis_index, harness.HARNESS_REDIS[1])

    sides = {
        name: Side(name, base, redis_index, database, broker, ws)
        for name, (base, redis_index, database, broker, ws) in SIDES.items()
    }
    for side in sides.values():
        # the seeded jobs would fire mid-run: the minute sys job (6, as in the broker journey)
        # and the two daily device jobs (4 at 11:08 publishes the gear frame, 5 at 11:13) — the
        # misfire policy fires a missed slot once at every restart, and a firing after the
        # observer connected would land its frame in a step's received list
        paused = side.client.put(
            "/monitor/job/changeStatus", json={"jobId": 6, "status": "1"}, headers=side.headers()
        ).json()
        if paused.get("code") != 200:
            print(f"{side.name}: could not pause the minute job: {paused}")
            return 2
        for job in (4, 5):
            paused = side.client.put(
                "/iot/job/changeStatus", json={"jobId": job, "status": "1"}, headers=side.headers()
            ).json()
            if paused.get("code") != 200:
                print(f"{side.name}: could not pause the device job {job}: {paused}")
                return 2
        left = side.client.get(
            "/iot/mqtt/clients",
            params={"serverCode": "MQTT", "pageSize": 200, "pageNum": 1},
            headers=side.headers(),
        ).json()
        stale = sorted(
            row["clientId"] for row in left.get("data") or [] if not re.fullmatch(r"server-\d+", row["clientId"])
        )
        if stale:
            print(f"{side.name}: session(s) of an earlier run are still in the broker's map: {stale}")
            return 2

    for side in sides.values():
        try:
            run(side)
        finally:
            side.cleanup()
            # a failed side still leaves its record, for the diagnosis
            (OUT / f"{side.name}.json").write_text(json.dumps(side.record, ensure_ascii=False, indent=1), encoding="utf-8")

    oracle, candidate = sides["oracle"], sides["candidate"]
    names = [s["name"] for s in oracle.record["steps"]]
    if names != [s["name"] for s in candidate.record["steps"]]:
        sys.exit(f"the two sides did not run the same steps: {names}")

    problems = 0
    for o, c in zip(oracle.record["steps"], candidate.record["steps"]):
        issues = diff_json(norm(mask_script_ids(o["result"])), norm(mask_script_ids(c["result"])))
        problems += len(issues)
        print(f"{'DIFF' if issues else 'ok  '} {o['name']:44s}")
        for issue in issues[:8]:
            print("      ", issue)
    issues = diff_json(norm(oracle.record["final"]["devices"]), norm(candidate.record["final"]["devices"]), "devices")
    problems += len(issues)
    print(f"{'DIFF' if issues else 'ok  '} final devices")
    for issue in issues[:8]:
        print("      ", issue)
    issues = diff_json(norm(oracle.record["final"]["counters"]), norm(candidate.record["final"]["counters"]), "counters")
    problems += len(issues)
    print(f"{'DIFF' if issues else 'ok  '} final counters")
    for issue in issues[:8]:
        print("      ", issue)

    for side in sides.values():
        for note in side.record["notes"]:
            print(f"note[{side.name}]", json.dumps(note, ensure_ascii=False)[:300])

    print("differences:", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
