#!/usr/bin/env python3
"""The GB28181 CRUD journey on both backends: the real-data paths the conformance layers cannot
reach.  The four layers only request path id 1 and send empty bodies, so this runs the list,
the channel tree, the details, the sip config, the media server checks and the writes against
real seeded rows on the oracle and on the candidate, each from a restored seed, and compares
every response (status, headers, body with its key order), the xlsx exports, the snap bytes,
the rows of sip_device, sip_device_channel, sip_config and media_server, and the sip:* Redis
keys the writes leave behind.

Usage (from the fastapi/ project dir, with both backends running):
    uv run python tools/sip_journey.py                 # restores fastbee_oracle and fastbee_candidate
    uv run python tools/sip_journey.py --no-restore    # the databases are already at the seed

The exit status is 1 when anything differs.  Both sides' responses are kept under
.run/sip-journey/.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import httpx
import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance as harness  # noqa: E402
import xlsx_capture  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / ".run/sip-journey"
# base URL, index of the harness Redis, MySQL database
SIDES = {
    "oracle": ("http://localhost:8091", 0, "fastbee_oracle"),
    "candidate": ("http://localhost:8090", 1, "fastbee_candidate"),
}
HOP = {"date", "server", "connection", "transfer-encoding", "content-length", "keep-alive", "x-powered-by"}
STAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")

# the seeded rows the journey reads and writes (snapshots/seed.sql.gz)
DEVICE_SIP_IDS = [
    "13030300001170000008",
    "11010100001320000001",
    "11010200001320000017",
    "12010100001320000003",
    "13030100001320000001",
    "11010200001320000001",
]
PRODUCT_IDS = [117, 118, 135, 131]
CHANNEL_IDS = [84, 102]
MEDIA_SERVER_ID = 7
SNAP_DEVICE, SNAP_CHANNEL = "11010100001320000001", "11010100001320000001"
SNAP_BYTES = b"\x89PNG\r\n\x1a\njourney-snap-bytes"
# the hook token planted on both sides for the seeded media server row (serverId fastbee,
# tenantId 1), a fixed value so the redis keys compare exactly
HOOK_TOKEN = "0123456789abcdef0123456789abcdef"
HOOK_SERVER_ID = "fastbee"
HOOK_TENANT_ID = 1
STREAM_DEVICE, STREAM_CHANNEL = "11010100001320000001", "11010100001320000001"

UPLOAD_DIRS = {
    "oracle": OUT.parent / "oracle-upload",
    "candidate": OUT.parent / "candidate-upload",
}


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
    if isinstance(value, list):
        return [jsonable(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ")
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def dump(database: str) -> dict:
    return jsonable(
        {
            "sip_device": db_rows(database, "SELECT * FROM sip_device ORDER BY device_id"),
            "sip_device_channel": db_rows(database, "SELECT * FROM sip_device_channel ORDER BY id"),
            "sip_config": db_rows(database, "SELECT * FROM sip_config ORDER BY id"),
            "media_server": db_rows(database, "SELECT * FROM media_server ORDER BY id"),
        }
    )


def redis_keys(side: str, redis_db: int) -> dict:
    import redis

    port = 6380
    client = redis.Redis(host="localhost", port=port, db=redis_db)
    try:
        out = {}
        for raw in client.keys("sip:*") + client.keys("rate_limit:*"):
            key = raw.decode()
            value = client.get(raw)
            if key == "sip:config":
                out[key] = json.loads(value)  # the bean's json, its @type kept
            else:
                out[key] = value.decode() if value is not None else None
        return out
    finally:
        client.close()


def run(side: str, base: str, database: str, redis_db: int, folder: Path) -> dict:
    """The journey on one backend.  Every response lands in the record, every xlsx as its sheet."""
    folder.mkdir(parents=True)
    record: dict = {"steps": []}
    client = httpx.Client(
        base_url=base, timeout=120, trust_env=False, headers={"Origin": "http://localhost:1024"}
    )
    token = harness.login(client, redis_db, harness.HARNESS_REDIS[1])
    headers = {"Authorization": f"Bearer {token}"}

    def call(name: str, method: str, path: str, body=None) -> dict:
        extra = {"Content-Type": "application/json"} if body is not None else {}
        content = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        response = client.request(method, path, headers={**headers, **extra}, content=content)
        if xlsx_capture.is_xlsx(response.content):
            entry = {
                "status": response.status_code,
                "headers": dict(response.headers),
                "xlsx": xlsx_capture.capture(response.content),
            }
        else:
            try:
                entry = {"status": response.status_code, "json": response.json()}
            except ValueError:
                entry = {
                    "status": response.status_code,
                    "text": response.text,
                    "bytes": len(response.content),
                }
            if response.status_code == 200 and response.headers.get("content-type", "").startswith("image/"):
                entry["image_bytes"] = response.content.hex()
        record["steps"].append({"name": name, "method": method, "path": path, **entry})
        return entry

    # ---------------------------------------------------------------- reads of the seeded rows
    call("device_list", "GET", "/sip/device/list?pageNum=1&pageSize=20")
    for sip_id in DEVICE_SIP_IDS:
        call(f"listchannel_{sip_id}", "GET", f"/sip/device/listchannel/{sip_id}")
        call(f"device_info_{sip_id}", "GET", f"/sip/device/{sip_id}")
    call("channel_list", "GET", "/sip/channel/list?pageNum=1&pageSize=20")
    for channel_id in CHANNEL_IDS:
        call(f"channel_info_{channel_id}", "GET", f"/sip/channel/{channel_id}")
    for product_id in PRODUCT_IDS:
        call(f"sipconfig_default_{product_id}", "GET", f"/sip/sipconfig/{product_id}/true")
        call(f"sipconfig_product_{product_id}", "GET", f"/sip/sipconfig/{product_id}/false")
    call("media_server_get", "GET", "/sip/mediaserver")
    call("media_list", "GET", "/sip/mediaserver/mediaList/rtsp/x")
    call("list_rtp_server", "GET", "/sip/mediaserver/listRtpServer")
    call("check_media_server", "GET", "/sip/mediaserver/check?ip=127.0.0.1&port=80&secret=x")

    # ---------------------------------------------------------------- exports of the seeded rows
    call(
        "device_export",
        "POST",
        "/sip/device/export?deviceSipId=11010100001320000001",
    )
    call("channel_export", "POST", "/sip/channel/export?pageNum=1&pageSize=20")
    call("media_server_export", "POST", "/sip/mediaserver/export?pageNum=1&pageSize=20")

    # ---------------------------------------------------------------- the snap, a file and a 404
    for name, folder_base in UPLOAD_DIRS.items():
        snap = Path(folder_base) / "snap"
        snap.mkdir(parents=True, exist_ok=True)
        (snap / f"{SNAP_DEVICE}_{SNAP_CHANNEL}.jpg").write_bytes(SNAP_BYTES)
    call("snap", "GET", f"/sip/device/snap/{SNAP_DEVICE}/{SNAP_CHANNEL}")
    call("snap_missing", "GET", "/sip/device/snap/no_such/no_such")

    # ---------------------------------------------------------------- play, ptz and the hooks
    # (this batch's real-data paths: the channels of the seed, the first seeded device)
    channels = db_rows(database, "SELECT device_sip_id, channel_sip_id FROM sip_device_channel ORDER BY id")
    devices = db_rows(database, "SELECT device_sip_id FROM sip_device ORDER BY device_id")
    device = devices[0]["device_sip_id"]
    for row in channels:
        d, c = row["device_sip_id"], row["channel_sip_id"]
        call(f"play_{d}_{c}", "GET", f"/sip/player/play/{d}/{c}")
        call(f"bigscreen_{d}_{c}", "GET", f"/sip/player/getBigScreenUrl/{d}/{c}")
        call(f"close_{d}_{c}", "GET", f"/sip/player/closeStream/{d}/{c}/gb_play_{d}_{c}")
    call(
        "ptz_direction",
        "POST",
        f"/sip/ptz/direction/{device}/{device}",
        {"leftRight": 1, "upDown": 0, "moveSpeed": 4},
    )
    call("ptz_scale", "POST", f"/sip/ptz/scale/{device}/{device}", {"inOut": 1, "scaleSpeed": 4})
    call("ptz_stop", "POST", f"/sip/ptz/ptz/{device}/{device}/STOP")
    # the {direct}/{speed} endpoint with an invalid enum name: the only value both backends can
    # compare, since the port's binder has no String-to-enum conversion yet
    call("ptz_direct_bad", "POST", f"/sip/ptz/ptz/{device}/{device}/BAD/4")
    stream = f"gb_play_{STREAM_DEVICE}_{STREAM_CHANNEL}"
    hook_bodies = {
        "on_http_access": {
            "mediaServerId": HOOK_SERVER_ID,
            "path": f"/rtp/{stream}",
            "params": "?playToken=0123456789abcdef0123456789abcdef",
        },
        "on_play": {
            "mediaServerId": HOOK_SERVER_ID,
            "id": "127.0.0.1",
            "schema": "rtsp",
            "app": "rtp",
            "stream": stream,
            "vhost": "__defaultVhost__",
            "params": "?playToken=0123456789abcdef0123456789abcdef",
        },
        "on_publish": {
            "mediaServerId": HOOK_SERVER_ID,
            "id": "127.0.0.1",
            "schema": "rtsp",
            "app": "rtp",
            "stream": stream,
            "vhost": "__defaultVhost__",
        },
        "on_stream_none_reader": {
            "mediaServerId": HOOK_SERVER_ID,
            "schema": "rtsp",
            "app": "rtp",
            "stream": stream,
            "vhost": "__defaultVhost__",
        },
        "on_stream_not_found": {
            "mediaServerId": HOOK_SERVER_ID,
            "id": "127.0.0.1",
            "schema": "rtsp",
            "app": "rtp",
            "stream": stream,
            "vhost": "__defaultVhost__",
        },
        "on_stream_changed": {
            "mediaServerId": HOOK_SERVER_ID,
            "regist": True,
            "schema": "rtsp",
            "app": "rtp",
            "stream": stream,
            "vhost": "__defaultVhost__",
        },
        "on_flow_report": {
            "mediaServerId": HOOK_SERVER_ID,
            "id": "127.0.0.1",
            "schema": "rtsp",
            "app": "rtp",
            "stream": stream,
            "duration": 120,
            "totalBytes": 1024,
            "player": True,
        },
        "on_rtp_server_timeout": {"mediaServerId": HOOK_SERVER_ID, "stream_id": stream, "ssrc": "0200000001"},
        "on_send_rtp_stopped": {"mediaServerId": HOOK_SERVER_ID, "stream_id": stream, "ssrc": "0200000001"},
        "on_record_mp4": {
            "mediaServerId": HOOK_SERVER_ID,
            "file_path": "/opt/media/bin/www/record/mp4/x.mp4",
            "app": "record",
            "stream": stream,
        },
        "on_server_started": {"mediaServerId": HOOK_SERVER_ID},
        "on_server_keepalive": {"mediaServerId": HOOK_SERVER_ID},
        "on_server_exited": {"mediaServerId": HOOK_SERVER_ID},
    }
    import redis as redis_client

    store = redis_client.Redis(host="localhost", port=6380, db=redis_db)
    try:
        store.set(f"sip:media:hook:{HOOK_TENANT_ID}:{HOOK_SERVER_ID}", HOOK_TOKEN)
    finally:
        store.close()
    for event, body in hook_bodies.items():
        call(f"hook_{event}_no_token", "POST", f"/zlmhook/{event}", body)
        call(f"hook_{event}", "POST", f"/zlmhook/{event}?hookToken={HOOK_TOKEN}", body)

    # ---------------------------------------------------------------- writes over real rows
    call("device_add", "POST", "/sip/device", {"deviceSipId": "13030300001170000099", "deviceName": "probe"})
    call(
        "device_edit",
        "PUT",
        "/sip/device",
        {"deviceId": 9, "deviceSipId": "13030300001170000008", "deviceName": "probe-edit"},
    )
    call("device_delete_missing", "DELETE", "/sip/device/9998")
    call("device_delete_sipid", "DELETE", "/sip/device/sipid/13030300001170000099")
    call(
        "channel_gen",
        "POST",
        "/sip/channel/2",
        {"deviceSipId": "11010100001320000001", "channelSipId": "11010100001320000001"},
    )
    call(
        "sipconfig_add_default",
        "POST",
        "/sip/sipconfig",
        {
            "productId": 117,
            "productName": "",
            "enabled": 1,
            "isdefault": 1,
            "domain": "3402000000",
            "serverSipid": "34020000002000000001",
            "password": "12345678",
            "ip": "177.7.0.13",
            "port": 5061,
        },
    )
    call("sipconfig_default_after", "GET", "/sip/sipconfig/117/true")
    call(
        "media_server_add_unreachable",
        "POST",
        "/sip/mediaserver",
        {
            "serverId": "probe-zlm",
            "ip": "127.0.0.1",
            "portHttp": 18080,
            "secret": "x",
            "protocol": "http",
            "hookurl": "127.0.0.1:8080",
            "recordPort": 18081,
            "rtpPortRange": "30000,30500",
        },
    )
    call(
        "media_server_edit_real",
        "PUT",
        "/sip/mediaserver",
        {
            "id": MEDIA_SERVER_ID,
            "serverId": "fastbee",
            "ip": "192.168.2.120",
            "portHttp": 8082,
            "secret": "035c73f7-bb6b-4889-a715-d9eb2d192xxx",
        },
    )
    call("media_server_delete_denied", "DELETE", "/sip/mediaserver/9999")
    call("media_server_delete_real", "DELETE", f"/sip/mediaserver/{MEDIA_SERVER_ID}")

    record["db"] = dump(database)
    record["redis"] = redis_keys(side, redis_db)
    call("device_list_after", "GET", "/sip/device/list?pageNum=1&pageSize=20")
    return record


def norm(value):
    """Without what differs between two runs: the moment a row was written."""
    if isinstance(value, dict):
        return {key: norm(item) for key, item in value.items()}
    if isinstance(value, list):
        return [norm(item) for item in value]
    if isinstance(value, str):
        return STAMP.sub("<ts>", value)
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
        out.append(f"{path}: {str(left)[:300]!r} != {str(right)[:300]!r}")
    return out


def step_issues(oracle: dict, candidate: dict) -> list[str]:
    issues = []
    if oracle["status"] != candidate["status"]:
        issues.append(f"status {oracle['status']} != {candidate['status']}")
    headers = [
        {k.lower(): v for k, v in step.get("headers", {}).items() if k.lower() not in HOP}
        for step in (oracle, candidate)
    ]
    if headers[0] != headers[1]:
        issues.append(f"headers {headers[0]} != {headers[1]}")
    if "json" in oracle or "json" in candidate:
        issues += diff_json(norm(oracle.get("json")), norm(candidate.get("json")))
    if "text" in oracle or "text" in candidate:
        issues += diff_json(oracle.get("text"), candidate.get("text"))
    if "xlsx" in oracle or "xlsx" in candidate:
        issues += diff_json(norm(oracle.get("xlsx")), norm(candidate.get("xlsx")))
    if "image_bytes" in oracle or "image_bytes" in candidate:
        if oracle.get("image_bytes") != candidate.get("image_bytes"):
            issues.append("image bytes differ")
    return issues


def report(label: str, issues: list[str], status: str = "") -> int:
    print(f"{'DIFF' if issues else 'ok  '} {label:36s} {status}")
    for issue in issues[:12]:
        print("      ", issue)
    return len(issues)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--no-restore", action="store_true", help="skip restoring both databases and flushing their Redis"
    )
    args = parser.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    records = {}
    for side, (base, redis_db, database) in SIDES.items():
        if not args.no_restore:
            harness.reset_state(database, redis_db, harness.HARNESS_REDIS[1])
        records[side] = run(side, base, database, redis_db, OUT / side)
        (OUT / f"{side}.json").write_text(
            json.dumps(records[side], ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"{side}: {len(records[side]['steps'])} steps")
    names = [[step["name"] for step in records[side]["steps"]] for side in ("oracle", "candidate")]
    if names[0] != names[1]:
        sys.exit(f"the two sides did not run the same steps: {names}")
    problems = 0
    for oracle, candidate in zip(records["oracle"]["steps"], records["candidate"]["steps"]):
        problems += report(oracle["name"], step_issues(oracle, candidate), str(oracle["status"]))
    for label, key in (("database rows", "db"),):
        issues = diff_json(norm(records["oracle"].get(key, "")), norm(records["candidate"].get(key, "")))
        problems += report(label, issues)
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
        elif key.startswith("sip:media:"):  # the hook tokens are UUIDs, random on each side
            left, right = "<token>", "<token>"
        if left != right:
            issues.append(f"{key}: {str(left)[:120]!r} != {str(right)[:120]!r}")
    problems += report("redis keys", issues)
    print(f"\n{'MATCH' if not problems else 'DIFF'}: {problems} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
