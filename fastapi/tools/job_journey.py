#!/usr/bin/env python3
"""The scheduler's journey on both backends: the seeded jobs fire on the minute (job 6 every
minute, job 5 every two) and each firing writes a sys_job_log row; a system job and a device job
created through the API fire on the 5-second grid and publish the device job's actions through the
platform's own client; a pause holds, a resume fires the stale slot at once (the misfire
instruction of RuoYi's mapping, 0), a run-now fires once; the minute job turns a device the
webhook marked offline back online (the broker's session map is the truth) and pushes the status
frame; the two-minute job expires the SIP device whose last_connect_time is past the timeout and
turns its IoT device offline.  Compared per step: the frames the observer device receives (topic,
payload bytes, QoS, retain), the sys_job_log rows written (joined by the cron slot both sides
fired, the durations masked, the start second kept), and the device/SIP rows the two scheduled
methods change.

Every step asserts what it expects: an observer that was refused, a frame that did not arrive, a
firing that did not happen is a failed step — never two empty lists compared equal.

Masked: the durations inside job_message, the row ids the restore draws, the absolute times (only
the second within the cron slot is kept).

Usage (from the fastapi/ project dir; the journey restarts both backends itself, because the
jobs a previous run created live in the schedulers' memory, and a crashed client leaves its
session in the broker's map):
    uv run python tools/job_journey.py                # restarts both, restores fastbee_oracle/candidate
    uv run python tools/job_journey.py --no-restart   # the instances are already freshly restarted

The exit status is 1 when anything differs.  Both sides' records are kept under
.run/job-journey/.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402
from broker_journey import (  # noqa: E402
    SIDES,
    TOKENS,
    Client,
    Side,
    diff_json,
    jsonable,
    norm,
)

OUT = Path(__file__).resolve().parent.parent / ".run/job-journey"

WEBHOOK = {"X-FastBee-Webhook-Token": TOKENS["FASTBEE_MQTT_WEBHOOK_TOKEN"]}
OBSERVER_SN = "D1ELV3A5TOJS"
OBSERVER_PRODUCT = 41
SIP_SERIAL = "11010200001320000001"  # the seed SIP device mapped to iot_device 140
SIP_DEVICE_ID = 140
SIP_CHANNEL_ID = 84
JOURNEY_SYS_JOB = "journey系统任务"
JOURNEY_DEVICE_JOB = "journey设备任务"

JOBS_SQL = (
    "SELECT job_log_id, job_name, job_group, invoke_target, job_message, status, create_time "
    "FROM sys_job_log WHERE job_log_id > %s ORDER BY job_log_id"
)
DURATION = re.compile(r"总共耗时：\d+毫秒")


def rows_since(database: str, base_id: int, job_name: str | None = None) -> list:
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    sql = JOBS_SQL[0 : JOBS_SQL.index("ORDER BY")]
    params: list = [base_id]
    if job_name:
        sql += " AND job_name = %s"
        params.append(job_name)
    sql += "ORDER BY job_log_id"
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        connection.close()


def execute(database: str, sql: str) -> None:
    """A write the step needs on both harness databases (they are restored before every run)."""
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4",
        autocommit=True,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
    finally:
        connection.close()


def read(database: str, sql: str) -> list:
    connection = pymysql.connect(
        host="127.0.0.1", port=3308, user="root", password="fastbee", database=database, charset="utf8mb4"
    )
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(sql)
            return cursor.fetchall()
    finally:
        connection.close()


def slot_of(create_time, seconds: int) -> int:
    """The cron slot the firing belongs to: the fire times sit on the absolute grid both sides
    share, so two sides that restarted seconds apart still fired the same slots."""
    import datetime as dt

    if isinstance(create_time, str):
        create_time = dt.datetime.fromisoformat(create_time)
    return int(create_time.replace(microsecond=0).timestamp()) // seconds


def content_of(row: dict, keep_second: bool = True) -> dict:
    """The part of a sys_job_log row that is not drawn: the duration inside job_message is, and for
    a firing whose moment the side drew (run now, a resume's stale slot) the second within the
    minute is drawn too."""
    import datetime as dt

    create_time = row["create_time"]
    if isinstance(create_time, str):  # a row the step recorded came through jsonable
        create_time = dt.datetime.fromisoformat(create_time)
    return {
        "job_name": row["job_name"],
        "job_group": row["job_group"],
        "invoke_target": row["invoke_target"],
        "job_message": DURATION.sub("总共耗时：<ms>毫秒", row["job_message"]),
        "status": row["status"],
        "second": create_time.second if keep_second else None,  # the offset from the minute boundary
    }


def joined_issues(oracle: list, candidate: list, seconds: int, at_least: int, label: str) -> list[str]:
    """The rows of one job, joined by the cron slot: every shared slot's content must be equal; a
    slot only one side has may sit at the start (its restart began one slot earlier)."""
    issues: list[str] = []
    slots_o = {slot_of(row["create_time"], seconds): row for row in oracle}
    slots_c = {slot_of(row["create_time"], seconds): row for row in candidate}
    shared = sorted(set(slots_o) & set(slots_c))
    only_o, only_c = sorted(set(slots_o) - set(slots_c)), sorted(set(slots_c) - set(slots_o))
    if not shared:
        return [f"{label}: no slot fired on both sides (oracle {len(oracle)} rows, candidate {len(candidate)} rows)"]
    for slot in only_o:
        if slot < shared[0]:
            continue
        issues.append(f"{label}: slot {slot} fired on the oracle only")
    for slot in only_c:
        if slot < shared[0]:
            continue
        issues.append(f"{label}: slot {slot} fired on the candidate only")
    if len(shared) < at_least:
        issues.append(f"{label}: only {len(shared)} shared slots, expected at least {at_least}")
    for slot in shared:
        issues += [
            f"{label} slot {slot}.{text}"
            for text in diff_json(content_of(slots_o[slot]), content_of(slots_c[slot]))
        ]
    return issues


def restart_instances() -> None:
    """Both instances fresh on the seed's rows: the schedulers forget the jobs an earlier run
    created (they live in memory) and the brokers forget its sessions.  The databases are restored
    before the start — a scheduler reads sys_job once, at start, so a job an earlier run paused or
    deleted would otherwise stay that way while the restored row says otherwise; the Redis indexes
    are flushed after it, so nothing the start wrote is left to compare.  The oracle's start runs
    as its own process."""
    import subprocess

    tools = Path(__file__).resolve().parent
    print("stopping both instances ...")
    subprocess.run(["bash", str(tools / "oracle.sh"), "stop"], check=True, capture_output=True)
    subprocess.run(["bash", str(tools / "candidate.sh"), "stop"], check=True, capture_output=True)
    for _base, redis_index, database, _broker, _ws in SIDES.values():
        harness.reset_state(database, redis_index, harness.HARNESS_REDIS[1])
    print("restarting the oracle ...")
    start = subprocess.Popen(
        ["bash", str(tools / "oracle.sh"), "start"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    start.wait()
    subprocess.run(["bash", str(tools / "oracle.sh"), "wait"], check=True)
    print("restarting the candidate ...")
    subprocess.run(["bash", str(tools / "candidate.sh"), "restart"], check=True, capture_output=True)
    subprocess.run(["bash", str(tools / "candidate.sh"), "wait"], check=True)
    for _base, redis_index, _database, _broker, _ws in SIDES.values():
        harness.harness_redis(redis_index, harness.HARNESS_REDIS[1]).flushdb()


def wait_for(predicate, timeout: float, what: str) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.5)
    print(f"      timed out waiting for {what}")
    return False


# ---------------------------------------------------------------- one side


def run(side: Side) -> None:
    side.t0 = time.time()
    side.clock = time.monotonic()
    base = read(side.database, "SELECT MAX(job_log_id) AS top FROM sys_job_log")[0]["top"] or 0
    product = read(
        side.database,
        f"SELECT mqtt_account, mqtt_password FROM iot_product WHERE product_id = {OBSERVER_PRODUCT}",
    )[0]
    account, password = str(product["mqtt_account"]), str(product["mqtt_password"])

    def step(name: str, got) -> None:
        now = time.monotonic()
        side.record["steps"].append({"name": name, "result": jsonable(got), "seconds": round(now - side.clock, 2)})
        side.clock = now

    def job6_count() -> int:
        return len(rows_since(side.database, base, "设备定时同步"))

    def job5_count() -> int:
        return len(rows_since(side.database, base, "监控在线状态更新"))

    # ------------------------------------------------- step 1: the seeded jobs fire on the minute
    ok = wait_for(
        lambda: job6_count() >= 2 and job5_count() >= 1,
        200,
        "two minute firings and one two-minute firing since the restore",
    )
    step("seeded jobs fire on the minute", {"waited_ok": ok, "job6": job6_count(), "job5": job5_count()})
    if not ok:
        raise SystemExit(f"{side.name}: the seeded jobs did not fire")
    oracle_log = rows_since(side.database, base, "设备定时同步")
    five_log = rows_since(side.database, base, "监控在线状态更新")
    step("seeded job rows compared", {
        "minute_job": [jsonable(row) for row in oracle_log],
        "two_minute_job": [jsonable(row) for row in five_log],
    })

    # ------------------------------------------------- step 2: a system job through the API
    created = side.client.post(
        "/monitor/job",
        json={
            "jobName": JOURNEY_SYS_JOB, "jobGroup": "DEFAULT",
            "invokeTarget": "ryTask.ryParams('journey')", "cronExpression": "*/5 * * * * ?",
            "misfirePolicy": "0", "concurrent": "1", "status": "0", "remark": "the journey's system job",
        },
        headers=side.headers(),
    ).json()
    listed = side.client.get(
        "/monitor/job/list", params={"jobName": JOURNEY_SYS_JOB, "pageSize": 10, "pageNum": 1},
        headers=side.headers(),
    ).json()
    rows = (listed.get("rows") or [])
    if created.get("code") != 200 or not rows:
        raise SystemExit(f"{side.name}: the system job was not created: {created} / {listed}")
    job_id = rows[0]["jobId"]
    # insertJob pauses the job (SysJobServiceImpl sets PAUSE): an administrator resumes it
    resumed = side.client.put(
        "/monitor/job/changeStatus", json={"jobId": job_id, "status": "0"}, headers=side.headers()
    ).json()
    if resumed.get("code") != 200:
        raise SystemExit(f"{side.name}: the system job could not be resumed: {resumed}")

    def journey_rows() -> list:
        return rows_since(side.database, base, JOURNEY_SYS_JOB)

    wait_for(lambda: len(journey_rows()) >= 3, 20, "the resumed job's first firings")
    step("system job fires every 5 seconds", {"jobId": job_id, "rows": [jsonable(r) for r in journey_rows()]})

    paused_count = len(journey_rows())
    paused = side.client.put(
        "/monitor/job/changeStatus", json={"jobId": job_id, "status": "1"}, headers=side.headers()
    ).json()
    time.sleep(6.5)  # at least one 5-second slot passes while the trigger is paused
    held = len(journey_rows())
    step("paused system job fires nothing", {
        "change_status": paused,
        "rows_while_paused": held,
        "rows_before": paused_count,
        "held": held == paused_count,  # a slot passed and wrote nothing
    })

    resumed_again = side.client.put(
        "/monitor/job/changeStatus", json={"jobId": job_id, "status": "0"}, headers=side.headers()
    ).json()
    grew = wait_for(lambda: len(journey_rows()) == paused_count + 1, 10, "the resumed stale slot firing")
    step("resumed system job fires the stale slot", {
        "change_status": resumed_again,
        "one_more_row": grew and len(journey_rows()) == paused_count + 1,
        "rows": [jsonable(r) for r in journey_rows()[paused_count:]],
    })

    ran = side.client.put("/monitor/job/run", json={"jobId": job_id}, headers=side.headers()).json()
    before = len(journey_rows())
    ran_ok = wait_for(lambda: len(journey_rows()) == before + 1, 8, "the run-now firing")
    row = journey_rows()[-1] if journey_rows() else None
    step("run now writes one row", {
        "run": ran,
        "one_more_row": ran_ok,
        "row": content_of(row, keep_second=False) if row else None,  # masked here: no raw row needed
    })

    deleted = side.client.delete(f"/monitor/job/{job_id}", headers=side.headers()).json()
    time.sleep(6.5)
    step("deleted system job fires nothing", {
        "delete": deleted,
        "rows_after_delete": len(journey_rows()),
        "held": len(journey_rows()) == before + 1,
    })

    # ------------------------------------------------- step 3: a device job publishes the actions
    observer = side.mqtt(f"S&{OBSERVER_SN}&{OBSERVER_PRODUCT}&1")
    connack = observer.connect(account, password)
    if connack != 0:
        raise SystemExit(f"{side.name}: the observer was refused, CONNACK {connack}")
    step("observer connect", {"connack": connack, "session_present": observer.session_present})
    seen = 0

    def received(count: int, wait: float = 6.0) -> list:
        nonlocal seen
        got = observer.wait_messages(seen + count, wait=wait)
        taken = got[seen:]
        seen += len(taken)
        return taken

    subscriptions = {
        suffix: observer.subscribe(f"/{OBSERVER_PRODUCT}/{OBSERVER_SN}{suffix}", 1)
        for suffix in ("/function/get", "/status/post")
    }
    step("observer subscribes", subscriptions)

    device_created = side.client.post(
        "/iot/job",
        json={
            "jobName": JOURNEY_DEVICE_JOB, "jobGroup": "DEFAULT",
            "jobType": 1, "productId": OBSERVER_PRODUCT, "deviceId": 108,
            "serialNumber": OBSERVER_SN, "deviceName": "★温湿度开关", "isAdvance": 0,
            "actions": json.dumps(
                [{"id": "gear", "name": "运行档位", "type": 2, "value": "1",
                  "deviceId": 108, "deviceName": "★温湿度开关"}], ensure_ascii=False
            ),
            "cronExpression": "*/5 * * * * ?", "misfirePolicy": "0", "concurrent": "1", "status": "0",
        },
        headers=side.headers(),
    ).json()
    # selectJobList always filters device_id = #{deviceId} (the XML's "1==1" condition): the
    # list answers nothing without the device
    listed = side.client.get(
        "/iot/job/list",
        params={"deviceId": 108, "jobName": JOURNEY_DEVICE_JOB, "pageSize": 10, "pageNum": 1},
        headers=side.headers(),
    ).json()
    rows = (listed.get("rows") or [])
    if device_created.get("code") != 200 or not rows:
        raise SystemExit(f"{side.name}: the device job was not created: {device_created} / {listed}")
    device_job_id = rows[0]["jobId"]

    frames_ok = wait_for(lambda: observer_frames(observer) >= seen + 2, 20, "the device job's firings")
    got = received(observer_frames(observer) - seen)
    device_rows = rows_since(side.database, base, JOURNEY_DEVICE_JOB)
    step("device job publishes the actions", {
        "jobId": device_job_id,
        "created": device_created,
        "frames": got,
        "rows": [jsonable(r) for r in device_rows],
        "fired": frames_ok and len(got) >= 2,
    })

    paused_count = observer_frames(observer)
    paused_rows = len(rows_since(side.database, base, JOURNEY_DEVICE_JOB))
    paused = side.client.put(
        "/iot/job/changeStatus", json={"jobId": device_job_id, "status": "1"}, headers=side.headers()
    ).json()
    time.sleep(6.5)
    step("paused device job publishes nothing", {
        "change_status": paused,
        "frames_after": observer_frames(observer),
        "rows_after": len(rows_since(side.database, base, JOURNEY_DEVICE_JOB)),
        "held": observer_frames(observer) == paused_count
        and len(rows_since(side.database, base, JOURNEY_DEVICE_JOB)) == paused_rows,
    })

    resumed_again = side.client.put(
        "/iot/job/changeStatus", json={"jobId": device_job_id, "status": "0"}, headers=side.headers()
    ).json()
    grew = wait_for(lambda: observer_frames(observer) == paused_count + 1, 10, "the resumed stale firing")
    got = received(observer_frames(observer) - seen)
    step("resumed device job publishes the stale slot", {
        "change_status": resumed_again,
        "frames": got,
        "one_more_frame": grew,
        "rows": [jsonable(r) for r in rows_since(side.database, base, JOURNEY_DEVICE_JOB)[paused_rows:]],
    })

    ran = side.client.put("/iot/job/run", json={"jobId": 4}, headers=side.headers()).json()
    ran_ok = wait_for(lambda: observer_frames(observer) >= seen + 1, 8, "the seeded job 4 firing")
    got = received(1)
    ran_rows = rows_since(side.database, base, "P")
    step("run now on the seeded job 4 publishes gear=2", {
        "run": ran,
        "frames": got,
        "one_frame": ran_ok and len(got) == 1,
        "payload": got[0]["payload"] if got else None,
        "rows": [jsonable(r) for r in ran_rows],
    })

    deleted = side.client.delete(f"/iot/job/{device_job_id}", headers=side.headers()).json()
    before = observer_frames(observer)
    time.sleep(6.5)
    step("deleted device job publishes nothing", {
        "delete": deleted,
        "frames_after": observer_frames(observer),
        "held": observer_frames(observer) == before,
    })

    # ------------------------------------------------- step 4: job 6 reconciles the webhook offline
    # the webhook marks the row offline but the broker's session stays: the next minute firing
    # finds the session and turns the device online again, pushing the status frame
    before_rows = job6_count()
    before_frames = observer_frames(observer)
    webhook = side.client.post(
        "/iot/tool/mqtt/webhook",
        json={"action": "client_disconnected", "clientid": f"S&{OBSERVER_SN}&{OBSERVER_PRODUCT}&1"},
        headers=side.headers() | WEBHOOK,
    )
    fired = wait_for(lambda: job6_count() > before_rows, 75, "the next minute firing of job 6")
    time.sleep(1.0)  # the publish lands on the broker's thread after the row is written
    got = observer.wait_messages(observer_frames(observer), wait=1.0)[before_frames:]
    device_row = read(
        side.database,
        f"SELECT serial_number, status FROM iot_device WHERE device_id = {108}",
    )[0]
    step("job 6 turns the webhook offline device online", {
        "webhook_status": webhook.status_code,
        "fired": fired,
        "frames_after_webhook": got,
        "online_frame": next((f for f in got if f["topic"].endswith("/status/post") and '"status":3' in f["payload"]), None),
        "device_row": device_row,
        "device_online": device_row["status"] == 3,
    })

    # ------------------------------------------------- step 5: job 5 expires the SIP device
    # the seed's SIP device has an old last_connect_time; its IoT device is put online first, so
    # the expiry really changes it (the row would otherwise compare no-change against no-change)
    execute(side.database, f"UPDATE iot_device SET status = 3 WHERE device_id = {SIP_DEVICE_ID}")
    execute(
        side.database,
        f"UPDATE sip_device_channel SET status = 2 WHERE id = {SIP_CHANNEL_ID}",
    )
    before_rows = job5_count()
    fired = wait_for(lambda: job5_count() > before_rows, 130, "the next two-minute firing of job 5")
    time.sleep(1.5)
    device_row = read(
        side.database, f"SELECT serial_number, status FROM iot_device WHERE device_id = {SIP_DEVICE_ID}"
    )[0]
    sip_rows = read(side.database, f"SELECT device_id, device_sip_id, online, last_connect_time FROM sip_device WHERE device_sip_id = '{SIP_SERIAL}'")
    channel_rows = read(side.database, f"SELECT id, device_sip_id, channel_sip_id, status FROM sip_device_channel WHERE device_sip_id = '{SIP_SERIAL}'")
    step("job 5 expires the SIP device", {
        "fired": fired,
        "device_row": device_row,
        "device_offline": device_row["status"] == 4,
        "sip_device": jsonable(sip_rows),
        "channels": jsonable(channel_rows),
        "channel_offline": all(row["status"] == 3 for row in channel_rows),
    })

    observer.disconnect()
    time.sleep(1.0)
    step("final device rows", {
        "devices": [
            {"serial_number": row["serial_number"], "status": row["status"]}
            for row in read(side.database, "SELECT serial_number, status FROM iot_device ORDER BY device_id")
        ],
    })


def observer_frames(observer: Client) -> int:
    with observer._lock:  # noqa: SLF001 -- the count of what arrived so far
        return len(observer.messages)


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
        # a connection that ended without a DISCONNECT is never removed from the broker's map (as
        # in Java): sessions an earlier run left behind would answer as differences
        left = side.client.get(
            "/iot/mqtt/clients",
            params={"serverCode": "MQTT", "pageSize": 200, "pageNum": 1},
            headers=side.headers(),
        ).json()
        if left.get("code") != 200:
            print(f"{side.name}: could not read the broker's session map: {left}")
            return 2
        stale = sorted(
            row["clientId"]
            for row in left.get("data") or []
            if not re.fullmatch(r"server-\d+", row["clientId"])
        )
        if stale:
            print(
                f"{side.name}: session(s) of an earlier run are still in the broker's session map: {stale}; "
                "restart both instances (bash tools/oracle.sh stop; tools/oracle.sh start; "
                "bash tools/candidate.sh restart) before this journey"
            )
            return 2

    records: dict[str, dict] = {}
    errors: dict[str, str] = {}

    def one_side(side: Side) -> None:
        try:
            run(side)
        except SystemExit as exit_:
            errors[side.name] = str(exit_)
        except Exception:  # noqa: BLE001 -- the run must record what happened
            import traceback

            errors[side.name] = traceback.format_exc()
        finally:
            side.cleanup()
            records[side.name] = side.record
            (OUT / f"{side.name}.json").write_text(
                json.dumps(side.record, ensure_ascii=False, indent=1), encoding="utf-8"
            )

    # the sides run at the same time: the cron firings sit on the absolute grid the two share,
    # so a sequential run would never share a slot with the other side's
    import threading

    threads = [threading.Thread(target=one_side, args=(side,), daemon=True) for side in sides.values()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        for name, error in errors.items():
            print(f"{name}: the side failed:\n{error}")
        return 2

    oracle, candidate = records["oracle"], records["candidate"]
    names = [s["name"] for s in oracle["steps"]]
    if names != [s["name"] for s in candidate["steps"]]:
        sys.exit(f"the two sides did not run the same steps: {names}")

    # the row lists the steps carried: the slot join compares the sys_job_log rows of the same
    # firing on both sides (the cron slots sit on the absolute grid), the frames are compared
    # against the frame the step expects, and everything else compares as it stands
    problems = 0
    for o, c in zip(oracle["steps"], candidate["steps"]):
        issues: list[str] = []
        name = o["name"]
        got_o, got_c = o["result"], c["result"]
        if name == "seeded job rows compared":
            issues = joined_issues(
                rows_of(got_o, "minute_job"), rows_of(got_c, "minute_job"), 60, 2, "minute job 6"
            ) + joined_issues(
                rows_of(got_o, "two_minute_job"), rows_of(got_c, "two_minute_job"), 60, 1, "two-minute job 5"
            )
        elif name == "system job fires every 5 seconds":
            issues = joined_issues(rows_of(got_o, "rows"), rows_of(got_c, "rows"), 5, 2, JOURNEY_SYS_JOB)
            if got_o.get("jobId") != got_c.get("jobId"):
                issues.append(f"jobId {got_o.get('jobId')} != {got_c.get('jobId')}")
        elif name == "resumed system job fires the stale slot":
            issues = diff_json(
                norm([content_of(r, keep_second=False) for r in rows_of(got_o, "rows")]),
                norm([content_of(r, keep_second=False) for r in rows_of(got_c, "rows")]),
                "resumed " + JOURNEY_SYS_JOB,
            )
        elif name == "run now writes one row":
            if norm(got_o.get("row")) != norm(got_c.get("row")):
                issues.append(f"the run-now row differs: {norm(got_o.get('row'))} != {norm(got_c.get('row'))}")
        elif name == "device job publishes the actions":
            issues = joined_issues(rows_of(got_o, "rows"), rows_of(got_c, "rows"), 5, 2, JOURNEY_DEVICE_JOB)
            issues += expected_frames(got_o, FRAME_DEVICE_JOB, "oracle")
            issues += expected_frames(got_c, FRAME_DEVICE_JOB, "candidate")
        elif name == "resumed device job publishes the stale slot":
            issues = expected_frames(got_o, FRAME_DEVICE_JOB, "oracle")
            issues += expected_frames(got_c, FRAME_DEVICE_JOB, "candidate")
            issues = issues + diff_json(
                norm([content_of(r, keep_second=False) for r in rows_of(got_o, "rows")]),
                norm([content_of(r, keep_second=False) for r in rows_of(got_c, "rows")]),
                "resumed " + JOURNEY_DEVICE_JOB,
            )
        elif name == "run now on the seeded job 4 publishes gear=2":
            issues = diff_json(
                norm([content_of(r, keep_second=False) for r in rows_of(got_o, "rows")]),
                norm([content_of(r, keep_second=False) for r in rows_of(got_c, "rows")]),
                "seeded job 4 rows",
            )
            want = '[{"bit":false,"id":"gear","remark":"设备定时","value":"2"}]'
            for side_name, got in (("oracle", got_o), ("candidate", got_c)):
                if got.get("payload") != want:
                    issues.append(f"{side_name}: job 4's frame payload is {got.get('payload')!r}, expected {want!r}")
                if not got.get("one_frame"):
                    issues.append(f"{side_name}: job 4 did not publish exactly one frame")
        elif name == "job 6 turns the webhook offline device online":
            issues += frame_issues(rows_of(got_o, "frames_after_webhook"), rows_of(got_c, "frames_after_webhook"), "job 6 frames")
            if norm(got_o.get("online_frame")) != norm(got_c.get("online_frame")):
                issues.append(f"the online frame differs: {norm(got_o.get('online_frame'))} != {norm(got_c.get('online_frame'))}")
            if not (got_o.get("device_online") and got_c.get("device_online")):
                issues.append("the device did not come back online on both sides")
            if not (got_o.get("fired") and got_c.get("fired")):
                issues.append("job 6 did not fire after the webhook on both sides")
        elif name == "job 5 expires the SIP device":
            if not (got_o.get("fired") and got_c.get("fired")):
                issues.append("job 5 did not fire on both sides")
            if not (got_o.get("device_offline") and got_c.get("device_offline")):
                issues.append("the SIP device's IoT device did not go offline on both sides")
            if not (got_o.get("channel_offline") and got_c.get("channel_offline")):
                issues.append("the SIP channels did not go offline on both sides")
            issues += diff_json(norm(got_o.get("sip_device")), norm(got_c.get("sip_device")), "sip_device")
            issues += diff_json(norm(got_o.get("channels")), norm(got_c.get("channels")), "sip_device_channel")
            issues += diff_json(norm(got_o.get("device_row")), norm(got_c.get("device_row")), "iot_device")
        else:
            issues = diff_json(norm(got_o), norm(got_c))

        # the boolean assertions the step made about itself
        issues += self_issues(got_o, got_c, name)

        problems += len(issues)
        print(f"{'DIFF' if issues else 'ok  '} {name:46s}")
        for issue in issues[:8]:
            print("      ", issue)

    for o, c in zip(oracle["steps"], candidate["steps"]):
        if abs(o.get("seconds", 0) - c.get("seconds", 0)) > 4:
            print(f"timing {o['name']:46s} oracle {o.get('seconds')}s, candidate {c.get('seconds')}s")

    print("differences:", problems)
    return 1 if problems else 0


def rows_of(result: dict, key: str) -> list:
    value = result.get(key)
    return value if isinstance(value, list) else []


FRAME_DEVICE_JOB = {
    "topic": f"/{OBSERVER_PRODUCT}/{OBSERVER_SN}/function/get",
    "payload": '[{"bit":false,"id":"gear","remark":"设备定时","value":"1"}]',
    "qos": 1,
    "retain": True,
}


def expected_frames(result: dict, want: dict, side_name: str) -> list[str]:
    """The step's frames against the frame it expects: a frame that did not arrive, or one with a
    different byte, is the step's failure — never two empty lists compared equal."""
    frames = rows_of(result, "frames")
    issues: list[str] = []
    if not frames:
        issues.append(f"{side_name}: no frame arrived for the step")
    for index, frame in enumerate(frames):
        issues += [f"{side_name} frame[{index}].{text}" for text in diff_json(norm(frame), norm(want))]
    return issues


def self_issues(oracle: dict, candidate: dict, name: str) -> list[str]:
    """The step's own assertions: a client that was refused, a frame that did not arrive, a row
    that is missing is a failed step — never an empty list compared with an empty list."""
    issues: list[str] = []
    checked = {
        "paused system job fires nothing": ["held"],
        "deleted system job fires nothing": ["held"],
        "resumed system job fires the stale slot": ["one_more_row"],
        "run now writes one row": ["one_more_row"],
        "paused device job publishes nothing": ["held"],
        "deleted device job publishes nothing": ["held"],
        "resumed device job publishes the stale slot": ["one_more_frame"],
    }
    for key in checked.get(name, []):
        for side_name, result in (("oracle", oracle), ("candidate", candidate)):
            if result.get(key) is not True:
                issues.append(f"{side_name}: the step's own assertion {key} did not hold: {result.get(key)}")
    return issues


def frame_issues(oracle: list, candidate: list, label: str) -> list[str]:
    """The frames compared one to one: a missing frame is a difference, never two empties equal."""
    issues: list[str] = []
    if len(oracle) != len(candidate):
        issues.append(f"{label}: {len(oracle)} frames on the oracle, {len(candidate)} on the candidate")
    for index, (o, c) in enumerate(zip(oracle, candidate)):
        issues += [f"{label}[{index}].{text}" for text in diff_json(norm(o), norm(c))]
    if not oracle:
        issues.append(f"{label}: no frame arrived on either side")
    return issues


if __name__ == "__main__":
    sys.exit(main())
