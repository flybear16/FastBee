#!/usr/bin/env python3
"""Differential conformance check: Python backend against the Java backend.

The Java backend is the oracle.  `record` replays a layer against it and stores
the responses under docs/baseline/;  `compare` replays the same requests
against the candidate and reports MATCH / DIFF / ERROR per request.

Both runs start from the same state: the target's database is restored from
snapshots/seed.sql.gz and its index in the harness Redis (port 6380) is
flushed.  The shared Redis on port 6379 and the development database `fastbee`
are never touched.

Layers:
  anonymous  every inventoried route without a token.  Proves that every route
             exists and that the security perimeter (public versus protected,
             status and error body) is identical.  Writes are sent only to
             protected routes, which reject them before the handler runs.
  authed     every GET route with an admin token and no query parameters.  Proves
             authenticated reads, permission expressions and JSON shapes.
  edge       hand-picked requests that pin HTTP-level behavior: trailing slash,
             unknown paths, wrong methods, HEAD, OPTIONS, CORS, bad paging and
             sorting input, locales, missing bodies.  Sent with a token unless
             marked anonymous.
  write      every non-GET route, with the cases written for it in
             tools/write_cases.json or one default case (an empty JSON body where
             the handler reads a body).  Each case gets its own restored database
             and login.  Proves the response, and what the request changed in the
             database (row by row) and in Redis, relative to the state after the
             login.  With several invalid fields the Java backend answers one of
             the validation messages at random: recording repeats such a request
             and keeps every message it gave (`variants`); a candidate matches
             when its message is among them (MATCH_VARIANT).

Comparison is strict: body key order counts, and every response header the
oracle sends (minus hop-by-hop and server-specific ones) must be present with
the same value.  tools/conformance_modes.yaml can set a request to `shape`
(keys and types only) or `skip`.

Usage (from the fastapi/ project dir):
    uv run tools/conformance.py record  --layer authed --target http://localhost:8091 --db fastbee_oracle --redis-db 0
    uv run tools/conformance.py compare --layer authed --target http://localhost:8090 --db fastbee_candidate --redis-db 1
"""

from __future__ import annotations

import argparse
import difflib
import functools
import gzip
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import redis
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dbkit
import xlsx_capture

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "docs/inventory/endpoints.json"
BASELINE = ROOT / "docs/baseline"
SEED = ROOT / "snapshots/seed.sql.gz"
MODES = ROOT / "tools/conformance_modes.yaml"
WRITE_CASES = ROOT / "tools/write_cases.json"
HARNESS_REDIS = ("localhost", 6380)
TEST_USER, TEST_PASSWORD = "admin", "Admin@12345"

VOLATILE = {"uuid", "img", "token", "captcha", "access_token", "tokenId", "nextValidTime"}
# Timestamps written during the run (login time, log rows, Spring's 404 body) differ between
# two runs by seconds.  A recent timestamp is replaced by a placeholder that keeps its
# format, so a candidate still has to emit the same shape (ISO with offset, or plain).
RECENT_SECONDS = 2 * 3600
# Some Java paths write timestamps in UTC while the process runs at +08:00 (login logs), so a
# timestamp is "from this run" when it is recent either as-is or shifted by the app offset.
APP_UTC_OFFSET_HOURS = 8
ISO_TS = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?([+-]\d\d:\d\d|Z)?$")
PLAIN_TS = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)$")
DB_NAME = re.compile(r"\bfastbee_[a-z]+")
OAUTH_STATE = re.compile(r"(state|code|wxBindMsgId)=[^&]+")
PORT = re.compile(r":809\d\b")  # the two servers under comparison listen on different ports
# a failed statement's text names the mapper XML inside the running jar
JAR_PATH = re.compile(r"jar:file:[^\]]+?/BOOT-INF/lib/")
# Headers that depend on the server, the clock or the framing, not on the application.
UNSTABLE_HEADERS = {"date", "server", "content-length", "connection", "keep-alive", "transfer-encoding"}

# Paths Spring Security serves without authentication.  Non-GET requests there
# would run the handler, so the anonymous layer skips them.
PUBLIC_PREFIXES = (
    "/",
    "/auth/",
    "/app/language/",
    "/captchaImage",
    "/iot/tool/download",
    "/iot/tool/mqtt/auth",
    "/register",
    "/login",
    "/test2/",
    "/wechat/",
    "/zlmhook/",
)

CORS = {"Origin": "http://a.example", "Access-Control-Request-Method": "GET"}
ENGLISH = {"language": "en-US"}
NOTES = "/profile/upload/fixture/notes.txt"  # a 35-byte text file under the profile directory
# (method, path, extra headers, authenticated).  The logout goes last: it ends the session.
EDGE_REQUESTS = [
    ("GET", "/system/user/list/", {}, True),
    ("GET", "//system/user/list", {}, True),
    ("GET", "/SYSTEM/user/list", {}, True),
    ("GET", "/no/such/path", {}, True),
    ("GET", "/no/such/path", {}, False),
    ("POST", "/system/user/list", {}, True),
    ("HEAD", "/system/user/list", {}, True),
    ("OPTIONS", "/system/user/list", {}, False),
    ("OPTIONS", "/system/user/list", CORS, False),
    ("GET", "/system/user/list", CORS, True),
    ("GET", "/system/user/abc", {}, True),
    ("GET", "/system/user/list?pageNum=abc&pageSize=xyz", {}, True),
    ("GET", "/system/user/list?pageSize=0", {}, True),
    ("GET", "/system/user/list?pageNum=0", {}, True),
    ("GET", "/system/user/list?pageNum=9999", {}, True),
    ("GET", "/system/user/list?orderByColumn=userName;drop", {}, True),
    ("GET", "/system/user/list?orderByColumn=userName&isAsc=descending", {}, True),
    ("GET", "/system/user/list?userName=admin&deptId=103", {}, True),
    ("GET", "/system/user/list", ENGLISH, True),
    ("GET", "/system/user/list", {"language": "zh-CN"}, True),
    ("GET", "/", ENGLISH, False),
    ("POST", "/login", {}, False),
    ("GET", "/iot/tool/ntp", {}, False),
    ("POST", "/system/config", {}, True),
    ("GET", "/system/user/profile", {}, True),
    # AbstractMessageConverterMethodProcessor.addContentDispositionHeader: a request URI whose last
    # segment ends in an extension Spring does not trust a browser with gets "inline;filename=f.txt"
    # on whatever JSON a message converter writes, from a handler or from an exception handler; the
    # 401 is written by the entry point itself and never carries it
    ("GET", "/monitor/cache/getKeys/x.skin", {}, True),
    ("GET", "/monitor/cache/getKeys/x.json", {}, True),
    ("GET", "/monitor/cache/getKeys/x.txt", {}, True),
    ("GET", "/monitor/cache/getKeys/x.jpg", {}, True),
    ("GET", "/monitor/cache/getKeys/1.html", {}, True),
    ("GET", "/monitor/cache/getKeys/.hidden", {}, True),
    ("GET", "/monitor/cache/getKeys/x;a=b.json", {}, True),
    ("GET", "/monitor/cache/getKeys/x;a=b.skin", {}, True),
    ("GET", "/monitor/cache/getValue/sys_config:/sys_config:sys.index.skinName", {}, True),
    ("GET", "/system/user/1.skin", {}, True),
    ("GET", "/system/user/1.jpg", {}, True),
    ("POST", "/monitor/cache/getKeys/x.skin", {}, True),
    ("GET", "/monitor/cache/getKeys/x.skin", {}, False),
    # the monitor lists with their filters, on the seed's rows and the harness's own session
    ("GET", "/monitor/online/list?ipaddr=127.0.0.1&userName=admin", {}, True),
    ("GET", "/monitor/online/list?ipaddr=10.0.0.1", {}, True),
    ("GET", "/monitor/online/list?userName=admin", {}, True),
    ("GET", "/monitor/online/list?userName=nobody", {}, True),
    ("GET", "/monitor/cache/getKeys/login_tokens:", {}, True),
    ("GET", "/monitor/cache/getKeys/sys_config:", {}, True),
    ("GET", "/monitor/logininfor/list?status=1&userName=admin&ipaddr=127.0.0.1", {}, True),
    ("GET", "/monitor/operlog/list?businessType=3&status=1&operName=admin", {}, True),
    ("GET", "/monitor/operlog/list/1", {}, True),
    # the generic downloads: a stored export, one with a Chinese name, one without the moment in
    # its name, the switch left out or empty, refused names, and resources under the profile directory
    ("GET", "/common/download?fileName=profile_20260101000000A001.txt", ENGLISH, True),
    ("GET", "/common/download?fileName=%E6%8A%A5%E5%91%8A_20260101000000A002.txt", ENGLISH, True),
    ("GET", "/common/download?fileName=plain.txt", ENGLISH, True),
    ("GET", "/common/download?fileName=profile_20260101000000A001.txt&delete=false", ENGLISH, True),
    ("GET", "/common/download?fileName=profile_20260101000000A001.txt&delete=", ENGLISH, True),
    ("GET", "/common/download?fileName=x.exe", ENGLISH, True),
    ("GET", "/common/download?fileName=../profile_20260101000000A001.txt", ENGLISH, True),
    ("GET", "/common/download/resource?resource=/profile/upload/fixture/notes.txt", ENGLISH, True),
    ("GET", "/common/download/resource?resource=/profile/avatar/fixture.png", ENGLISH, True),
    ("GET", "/common/download/resource?resource=/profile/upload/fixture", ENGLISH, True),
    ("GET", "/common/download/resource?resource=notes.txt", ENGLISH, True),
    ("GET", "/common/download/resource?resource=/profile/upload/notes.php", ENGLISH, True),
    ("GET", "/iot/tool/ntp?deviceSendTime=1700000000000", ENGLISH, True),
    ("GET", "/iot/tool/ntp?deviceSendTime=abc", ENGLISH, True),
    ("GET", "/test/user/abc", ENGLISH, True),
    ("GET", "/tool/swagger/", ENGLISH, True),
    # the static files under /profile/** (tools/upload_fixtures.py writes them with a fixed time)
    *[(method, NOTES, ENGLISH, True) for method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "DELETE")],
    *[
        (method, "/profile/upload/fixture/missing.txt", ENGLISH, True)
        for method in ("GET", "HEAD", "OPTIONS", "POST")
    ],
    *[
        ("GET", path, ENGLISH, True)
        for path in (
            "/profile/upload/fixture",
            "/profile/upload/fixture/",
            "/profile",
            "/profile/",
            "/profile/WEB-INF/web.xml",
            "/profile/upload/fixture/page.js",
            "/profile/upload/fixture/data.json",
            "/profile/upload/fixture/empty.txt",
            "/profile/upload/fixture/none",
            "/profile/upload/fixture/%E6%8A%A5%E5%91%8A.txt",
            "/profile/avatar/fixture.png",
        )
    ],
    *[
        ("GET", NOTES, {**ENGLISH, **headers}, True)
        for headers in (
            {"If-Modified-Since": "Tue, 14 Nov 2023 22:13:20 GMT"},  # the file's own second
            {"If-Modified-Since": "Tue, 14 Nov 2023 22:13:19 GMT"},
            {"If-Modified-Since": "Wed, 15 Nov 2023 06:13:20 GMT"},
            {"If-Modified-Since": "garbage"},
            {"If-Modified-Since": "2024-01-01T00:00:00Z"},
            {"If-Modified-Since": "Tue, 14 Nov 2023 22:13:20 GMT; length=35"},
            {"If-Modified-Since": "Tuesday, 14-Nov-23 22:13:20 GMT"},
            {"If-Modified-Since": "Tue Nov 14 22:13:20 2023"},
            {"If-Unmodified-Since": "Tue, 14 Nov 2023 22:13:19 GMT"},
            {"If-Unmodified-Since": "Tue, 14 Nov 2023 22:13:20 GMT"},
            {
                "If-Unmodified-Since": "Tue, 14 Nov 2023 22:13:20 GMT",
                "If-Modified-Since": "Wed, 15 Nov 2023 06:13:20 GMT",
            },
            {"If-None-Match": '"x"'},
            {"If-Range": '"x"', "If-Modified-Since": "Wed, 15 Nov 2023 06:13:20 GMT"},
        )
    ],
    *[
        ("GET", NOTES, {**ENGLISH, "Range": value}, True)
        for value in (
            "bytes=0-4",
            "bytes=15-",
            "bytes=-5",
            "bytes=-999",
            "bytes=0-999",
            "bytes=0-0",
            "bytes= 0-1",
            "bytes=+5-+7",
            "bytes=20-",
            "bytes=-0",
            "bytes=1-0",
            "items=0-4",
            "bytes=abc",
            "bytes=",
            "",  # no value at all: no range, which goes out as a multipart body of its closing line
            "bytes=,,,",
            "bytes=0- 1",
            "bytes=0 -1",
            "bytes=1_0-12",
            "bytes=5,+7",
            "bytes=0-1,3-4",  # multipart: the boundary is masked, its length still differs on a HEAD
            "bytes=0-1,,3-4",
            "bytes=-",
            "bytes=--5",
            "bytes=99999999999999999999-",
            "bytes=" + ",".join(["0-1"] * 101),
        )
    ],
    ("HEAD", NOTES, {**ENGLISH, "Range": "bytes=0-4"}, True),
    ("HEAD", NOTES, {**ENGLISH, "Range": "bytes=1-0"}, True),
    ("GET", "/profile/upload/fixture/empty.txt", {**ENGLISH, "Range": "bytes=0-"}, True),
    ("GET", NOTES, ENGLISH, False),
    ("HEAD", NOTES, ENGLISH, False),
    ("POST", NOTES, ENGLISH, False),
    ("OPTIONS", NOTES, ENGLISH, False),
    ("POST", "/logout", {}, True),
]


def load_endpoints() -> list[dict]:
    return json.loads(INVENTORY.read_text(encoding="utf-8"))


def load_modes() -> dict:
    return yaml.safe_load(MODES.read_text(encoding="utf-8")) if MODES.exists() else {}


def harness_redis(index: int, port: int = HARNESS_REDIS[1]) -> redis.Redis:
    return redis.Redis(host=HARNESS_REDIS[0], port=port, db=index)


def reset_state(database: str, redis_db: int, redis_port: int) -> None:
    if redis_port == 6379:
        sys.exit("refusing to flush a database on the shared Redis")
    import upload_fixtures

    upload_fixtures.write_download_fixtures()  # the generic downloads read the shared profile directory
    dbkit.cmd_restore(argparse.Namespace(target=database, src=SEED))
    harness_redis(redis_db, redis_port).flushdb()
    print(f"restored {database} from seed and flushed harness redis db {redis_db}")


def login(client: httpx.Client, redis_db: int, redis_port: int, password: str = TEST_PASSWORD) -> str:
    captcha = client.get("/captchaImage").json()
    answer = json.loads(harness_redis(redis_db, redis_port).get(f"captcha_codes:{captcha['uuid']}"))
    body = {"username": TEST_USER, "password": password, "code": answer, "uuid": captcha["uuid"]}
    response = client.post("/login", json=body).json()
    if "token" not in response:
        sys.exit(f"login failed on the target: {response}")
    return response["token"]


def probe_path(endpoint: dict) -> str:
    return re.sub(r"\{[^}]+\}", "1", endpoint["paths"][0])


# fastbee-http's stress endpoint: a faithful call runs 20000 batches x 100 loopback requests
# and takes the better part of an hour.  The port implements it as written, but no layer may
# send it authenticated; its anonymous 401 is compared like any other route's.
UNSENT_AUTHED = frozenset({"GET /async/test"})


def layer_requests(layer: str, endpoints: list[dict]) -> list[tuple[dict, str, str]]:
    """(endpoint, method, path) for every inventory request a layer sends."""
    out, skipped = [], []
    for ep in endpoints:
        path = probe_path(ep)
        methods = ep["http_methods"] or ["GET"]
        if layer == "authed":
            if "GET" in methods:
                if f"GET {path}" in UNSENT_AUTHED:
                    print(f"skip slow authed: GET {path}")
                else:
                    out.append((ep, "GET", path))
            continue
        public = any(path == p or (p != "/" and path.startswith(p)) for p in PUBLIC_PREFIXES)
        for method in methods:
            if method == "GET" or not public:
                out.append((ep, method, path))
            else:
                skipped.append(f"{method} {path}")
    for entry in skipped:
        print(f"skip public write: {entry}")
    return out


def request_key(method: str, path: str, headers: dict) -> str:
    label = "".join(f" [{k}={v}]" for k, v in headers.items())
    return f"{method} {path}{label}"


# ---------------------------------------------------------------- the write layer

SETTLE_SECONDS = 0.6  # the Java backend writes its log rows through a 10 ms delayed executor
# Tables the scheduler's own jobs write while a case runs, whatever the request does.
IGNORED_TABLES = {
    "sys_job_log",
    *[
        f"qrtz_{name}"
        for name in (
            "blob_triggers",
            "calendars",
            "cron_triggers",
            "fired_triggers",
            "job_details",
            "locks",
            "paused_trigger_grps",
            "scheduler_state",
            "simple_triggers",
            "simprop_triggers",
            "triggers",
        )
    ],
}
# Columns whose value is a measurement of this run.
IGNORED_COLUMNS = {"sys_oper_log": {"cost_time"}}
_POSITION_SLOTS: tuple[int, int] | None = None
# a device the backend adds on its own (POST /iot/device/relateUser for a number it does not know)
# gets a random longitude and latitude, a double printed with all its digits (the seed's positions
# have six), and the product's name with two random digits; GET /iot/device/generator answers a
# number drawn at random: D, a user id, ten capitals and digits, or D and eleven hex digits
RANDOM_POSITION = re.compile(r"(?<![\d.])\d{1,3}\.\d{13,}(?![\d.])")
DEVICE_NAME_SUFFIX = re.compile(r"(?<=[\u4e00-\u9fff])\d{2}(?![0-9])")
GENERATED_NUMBER = re.compile(r'("data":")D(?:[0-9]{1,6}[A-Z0-9]{10}|[0-9A-F]{11})(")')
# the same number compared as a JSON value, for the one request that draws it; a device added on
# its own is stored with the position it drew, six digits once the database has rounded it, so
# those two columns of its row are a measurement of the run too
GENERATED_DEVICE_NUMBER = re.compile(r"D(?:[0-9]{1,6}[A-Z0-9]{10}|[0-9A-F]{11})")
DEVICE_ROW = "INSERT INTO `iot_device` VALUES ("
# columns whose value a run draws (a snowflake id names each service invocation)
DRAWN_COLUMNS: dict[str, dict[str, str]] = {
    "iot_function_log": {"message_id": "'<snowflake>'"},
    "iot_script": {"script_id": "'<snowflake>'"},
    "iot_scene": {"chain_name": "'<snowflake>'", "el_data": "'<el>'"},
    "iot_scene_script": {"script_id": "'<snowflake>'"},
}
DRAWN_NUMBER = re.compile(r"^[A-Z]?\d{18,19}$")
# a snowflake id inside the quoted bean: escaped quotes around it, an EL string inside el_data
OPER_LOG_SNOWFLAKE = re.compile(r"(?<![0-9A-Z])[A-Z]?[0-9]{18,19}(?![0-9])")
_drawn_slots: dict[str, set[int]] | None = None
# with a T, as Jackson writes a date, or with a space, as a datetime column or a cached bean holds one
ISO_IN_TEXT = re.compile(
    r"(?P<iso>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d{1,6})?(?P<zone>[+-]\d\d:\d\d|Z)?"
    r"|(?P<plain>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.\d{1,6})?"
)
# a baseline recorded before the fraction was dropped keeps it after the placeholder
TS_FRACTION = re.compile(r"(<ts>)\.\d{1,6}")
# the frames of a Java stack trace in an operation log row: the port cannot write the same ones
TRACE_FRAMES = re.compile(r"(\\n\tat )[^']*")
EPOCH_MS_IN_TEXT = re.compile(r"(?<![\w.])(1\d{11,12})(?![\w.])")
# a BCrypt hash carries a random salt: two runs never write the same text for one password
BCRYPT_IN_TEXT = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")
# the credentials a new product is given are drawn at random: 15 capitals and digits after P or K,
# and a product's authorize code is 32 hexadecimal capitals
MQTT_CREDENTIAL = re.compile(r"(?<![A-Za-z0-9])[PK][A-Z0-9]{15}(?![A-Za-z0-9])")
AUTHORIZE_CODE = re.compile(r"(?<![A-Za-z0-9])[0-9A-F]{32}(?![A-Za-z0-9])")
# the name FileUploadUtils gives a stored file: the moment as yyyyMMddHHmmss, the machine code and
# a counter of the process, which no two backends share
UPLOADED_NAME = re.compile(r"(_)(\d{14})A\d{3}(\.\w+)")
# a session's expiry is its login moment plus the configured lifetime: the clock again, hours ahead
EXPIRY_IN_TEXT = re.compile(r'("expireTime":)(1\d{12})(?![\d.])')
# the session's token, a random uuid, is also stored inside the cached LoginUser
TOKEN_IN_TEXT = re.compile(r'("token":")[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(")')
# and the signed request token a password change leaves in it
JWT_IN_TEXT = re.compile(r'("requestToken":")[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(")')
# the cache monitor lists the sessions by that same uuid, as the key it is stored under
LOGIN_TOKEN_KEY = re.compile(r"(login_tokens:)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# the name of a generic download: the moment of the download before the name the export stored,
# which may begin with its own digits; at the start of a header value or after filename=
DISPOSITION_MILLIS = re.compile(r"(filename=|filename\*=utf-8''|^)(1\d{12})")
# each backend has its own profile directory; a download of that directory itself answers its name
PROFILE_DIR_NAME = re.compile(
    r"(filename=|filename\*=utf-8''|^)(oracle-upload|candidate-upload|uploadPath)(?![\w-])"
)
# FileUploadUtils stores an upload under the day it arrives: a baseline recorded on another day
# names another month and day in the path
UPLOAD_DAY = re.compile(r"(/profile/(?:upload|avatar)/\d{4}/)\d{1,2}/\d{1,2}(?=/)")
# a multipart/byteranges answer names a random boundary of 30 to 40 characters of its own alphabet:
# in its type, at the start of every part, and on its closing line (which ends the body)
MULTIPART_BOUNDARY = re.compile(r"(--)([A-Za-z0-9_-]{30,40})(?=--|\r\n)")
BOUNDARY_IN_TYPE = re.compile(r"(boundary=)[A-Za-z0-9_-]{30,40}$")


def load_cases() -> dict[str, list[dict]]:
    """The cases written by hand for a request key ("POST /system/notice"), in tools/write_cases.json."""
    return json.loads(WRITE_CASES.read_text(encoding="utf-8")) if WRITE_CASES.exists() else {}


def write_requests(endpoints: list[dict], cases: dict[str, list[dict]]) -> list[tuple[dict, str, str, dict]]:
    """(endpoint, method, path, case): every non-GET route with the cases written for it or one
    empty default case, every other route that has cases, and the cases written for a request
    that is not a handler of the inventory (the logout of the security chain)."""
    out, covered = [], set()
    for ep in endpoints:
        path = probe_path(ep)
        for method in ep["http_methods"] or ["GET"]:
            own = cases.get(f"{method} {path}")
            covered.add(f"{method} {path}")
            if method == "GET" and not own:
                continue
            # the default case: an empty JSON body where the handler reads a body, nothing otherwise
            default = {"body": {}} if any(param["kind"] == "body" for param in ep.get("params", ())) else {}
            for case in own or [default]:
                out.append((ep, method, case.get("path", path), case))
    for key, own in cases.items():
        if key not in covered:
            method, path = key.split(" ", 1)
            out += [({}, method, case.get("path", path), case) for case in own]
    return out


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def login_log_rows(database: str) -> int:
    query = f"select count(*) from `{database}`.sys_logininfor"
    return int(dbkit.run(dbkit.MYSQL + ["-N", "-e", query]).decode().strip() or 0)


def await_login_log(database: str, before: int, timeout: float = 15) -> None:
    """The backend writes the login's row in sys_logininfor from a delayed executor.  It has to be
    there before the "before" snapshot, or it shows up as a change of the case."""
    deadline = time.monotonic() + timeout
    while login_log_rows(database) <= before:
        if time.monotonic() > deadline:
            return
        time.sleep(0.05)


def payload(case: dict) -> dict:
    """What httpx sends for a case: `body` as JSON, `raw` as the bytes written (with
    `content_type`), `form` as form fields, `files` as {"part": "path under the project"} (a
    multipart upload, with the `form` fields in the same body)."""
    out = {}
    if "body" in case:
        out["json"] = case["body"]
    if "raw" in case:
        out["content"] = case["raw"].encode("utf-8")
    if "form" in case:
        out["data"] = case["form"]
    if "files" in case:
        out["files"] = {
            part: (Path(path).name, (ROOT / path).read_bytes(), XLSX_TYPE if path.endswith(".xlsx") else None)
            for part, path in case["files"].items()
        }
    parts = []  # several files under one part name, and plain parts where a file is expected
    for part, paths in case.get("files_list", {}).items():
        parts += [(part, (Path(path).name, (ROOT / path).read_bytes(), None)) for path in paths]
    for part, value in case.get("plain_parts", {}).items():
        parts.append((part, (None, value, "text/plain")))
    if parts:
        out["files"] = parts
    return out


def case_headers(case: dict) -> dict:
    return {
        **(case.get("headers") or {}),
        **({"Content-Type": case["content_type"]} if "raw" in case and "content_type" in case else {}),
    }


def split_values(text: str) -> list[str]:
    """The top-level values of a mysqldump `VALUES (...)` list."""
    values, start, depth, quoted, index = [], 0, 0, False, 0
    while index < len(text):
        char = text[index]
        if quoted:
            if char == "\\":
                index += 1
            elif char == "'":
                quoted = False
        elif char == "'":
            quoted = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            values.append(text[start:index])
            start = index + 1
        index += 1
    values.append(text[start:])
    return values


def column_masks() -> dict[str, dict[int, str]]:
    """For each table with ignored columns: the position of each in the dump's INSERT, and what
    replaces its value.  The positions come from the snapshot's CREATE TABLE statements: right
    after a restore, information_schema can still be catching up with the dropped tables."""
    schema = gzip.decompress(SEED.read_bytes()).decode("utf-8", "backslashreplace")
    masks: dict[str, dict[int, str]] = {}
    for table, columns in IGNORED_COLUMNS.items():
        block = re.search(rf"CREATE TABLE `{re.escape(table)}` \((.*?)\n\) ENGINE", schema, re.S)
        names = re.findall(r"^  `([^`]+)`", block.group(1), re.M)
        masks[table] = {names.index(column): "'<n>'" for column in columns}
    return masks


def normalize(text: str, anchor: datetime | None = None) -> str:
    """A timestamp written during the run, a recent epoch millisecond, a BCrypt hash, the moment
    and counter in the name of a stored upload, the database name and the port become placeholders,
    in responses and in the text stored in the database and Redis.  ``anchor`` is when the text was
    written, for a recorded baseline."""

    def moment(match: re.Match) -> str:
        # the zone offset stays, the fraction of a second does not: fastjson writes a Date's millis
        stamp = match.group("iso") or match.group("plain")
        try:
            if not _recent(datetime.fromisoformat(stamp), anchor):
                return match.group(0)
        except ValueError:
            return match.group(0)
        return "<ts>" + (match.group("zone") or "")

    text = TS_FRACTION.sub(r"\1", ISO_IN_TEXT.sub(moment, text))
    text = UPLOADED_NAME.sub(lambda match: _uploaded(match, anchor), text)
    text = BCRYPT_IN_TEXT.sub("<bcrypt>", text)
    text = UPLOAD_DAY.sub(r"\1<month>/<day>", text)
    text = AUTHORIZE_CODE.sub("<code>", MQTT_CREDENTIAL.sub("<mqtt>", text))
    text = RANDOM_POSITION.sub(
        "<random>", DEVICE_NAME_SUFFIX.sub("<n2>", GENERATED_NUMBER.sub(r"\1<device-num>\2", text))
    )
    text = EXPIRY_IN_TEXT.sub(r"\1<epoch-ms>", text)
    text = TOKEN_IN_TEXT.sub(r"\1<token>\2", text)
    text = JWT_IN_TEXT.sub(r"\1<jwt>\2", text)
    text = EPOCH_MS_IN_TEXT.sub(
        lambda m: "<epoch-ms>" if _recent_epoch_millis(int(m.group(1)), anchor) else m.group(1), text
    )
    text = TRACE_FRAMES.sub(r"\1<trace>", text)
    if DEVICE_ROW in text[:60]:
        text = mask_device_position(text)
    elif "INSERT INTO `iot_function_log` VALUES (" in text[:80]:  # with or without the diff's +
        text = mask_drawn_columns(text)
    elif "INSERT INTO `sys_oper_log` VALUES (" in text[:80]:  # with or without the diff's sign
        # the operation log quotes the request's bean, which carries the ids the run drew
        text = OPER_LOG_SNOWFLAKE.sub("<snowflake>", text)
    return PORT.sub(":<port>", JAR_PATH.sub("jar:file:<jar>!/BOOT-INF/lib/", DB_NAME.sub("<db>", text)))


def device_position_slots() -> tuple[int, int]:
    """Where longitude and latitude stand in a dumped iot_device row, from the snapshot's CREATE
    TABLE statement."""
    global _POSITION_SLOTS
    if _POSITION_SLOTS is None:
        schema = gzip.decompress(SEED.read_bytes()).decode("utf-8", "backslashreplace")
        block = re.search(r"CREATE TABLE `iot_device` \((.*?)\n\) ENGINE", schema, re.S)
        names = re.findall(r"^  `([^`]+)`", block.group(1), re.M)
        _POSITION_SLOTS = (names.index("longitude"), names.index("latitude"))
    return _POSITION_SLOTS


def mask_device_position(line: str) -> str:
    """A dumped iot_device row (with the diff's + or - before it) with its longitude and latitude
    replaced, wherever the row was written."""
    start = line.index(DEVICE_ROW)
    head = start + len(DEVICE_ROW)
    values = split_values(line[head:-1])
    for slot in device_position_slots():
        values[slot] = "'<position>'"
    return line[:head] + ",".join(values) + ")"


def drawn_column_slots() -> dict[str, set[int]]:
    """For each table with drawn columns: their positions in the dump's INSERT, from the
    snapshot's CREATE TABLE statements."""
    global _drawn_slots
    if _drawn_slots is None:
        schema = gzip.decompress(SEED.read_bytes()).decode("utf-8", "backslashreplace")
        _drawn_slots = {}
        for table, columns in DRAWN_COLUMNS.items():
            block = re.search(rf"CREATE TABLE `{re.escape(table)}` \((.*?)\n\) ENGINE", schema, re.S)
            names = re.findall(r"^  `([^`]+)`", block.group(1), re.M)
            _drawn_slots[table] = {
                names.index(column): placeholder for column, placeholder in columns.items()
            }
    return _drawn_slots


def mask_drawn_columns(line: str) -> str:
    """A dumped row whose drawn columns hold numbers this run drew: the value is replaced where
    the column is one, and kept where it holds anything else."""
    prefix, _, rest = line.partition(" VALUES (")
    table = prefix.split("`")[1]
    values = split_values(rest[:-2])  # the dump line ends with ");
    placeholders = drawn_column_slots()[table]
    for slot, placeholder in placeholders.items():
        if placeholder == "'<el>'" or DRAWN_NUMBER.match(values[slot].strip("'")):
            values[slot] = placeholder
    return prefix + " VALUES (" + ",".join(values) + ");"


def snapshot_state(database: str, redis_db: int, redis_port: int, masks: dict) -> tuple[list[str], Counter]:
    """The database as canonical dump lines with the ignored columns masked, and the keys of the
    harness Redis index: each distinct "key: value" entry with how often it occurs."""
    lines = []
    for line in dbkit.canonical(database, IGNORED_TABLES):
        if line.startswith("INSERT INTO `"):
            table = line.split("`", 3)[1]
            if table in masks:
                prefix = f"INSERT INTO `{table}` VALUES ("
                values = split_values(line[len(prefix) : -1])
                for position, placeholder in masks[table].items():
                    values[position] = placeholder
                line = prefix + ",".join(values) + ")"
        lines.append(normalize(line))
    store = harness_redis(redis_db, redis_port)
    keys: Counter = Counter()
    for key in store.keys("*"):
        name = key.decode()
        # a session's key carries a random uuid and its value the token: both become one placeholder
        entry = (
            "login_tokens: <session>"
            if name.startswith("login_tokens:")
            else f"{name}: {redis_value(store, key)}"
        )
        keys[entry] += 1
    return lines, keys


def redis_value(store, key) -> str:
    """What a key holds, whatever its type: a string as it is, a hash by field name, a list in
    order, a set sorted, a sorted set by score and member."""
    kind = store.type(key)
    kind = kind.decode() if isinstance(kind, bytes) else kind
    text = lambda raw: normalize(raw.decode("utf-8", "replace"))  # noqa: E731
    if kind == "string":
        return text(store.get(key))
    if kind == "hash":
        pairs = sorted((field.decode(), text(raw)) for field, raw in store.hgetall(key).items())
        return "{" + ", ".join(f"{field}={value}" for field, value in pairs) + "}"
    if kind == "list":
        return "[" + ", ".join(text(raw) for raw in store.lrange(key, 0, -1)) + "]"
    if kind == "set":
        return "{" + ", ".join(sorted(text(raw) for raw in store.smembers(key))) + "}"
    if kind == "zset":
        members = store.zrange(key, 0, -1, withscores=True)
        return "[" + ", ".join(f"{text(raw)}:{score:g}" for raw, score in members) + "]"
    return f"<{kind}>"


def changed(before: list[str] | Counter, after: list[str] | Counter) -> list[str]:
    """What differs between two snapshots, each line signed; a changed value appears as removed
    and added."""
    if isinstance(before, Counter):
        return sorted(
            [f"- {entry} x{count}" for entry, count in (before - after).items()]
            + [f"+ {entry} x{count}" for entry, count in (after - before).items()]
        )
    return [
        line
        for line in difflib.unified_diff(before, after, "", "", lineterm="", n=0)
        if line[:1] in "+-" and line[:3] not in ("+++", "---")
    ]


def without_login_log(lines: list[str]) -> list[str]:
    """The harness's own login writes a "Login successful" row in sys_logininfor; it is no effect
    of the case, and a backend that writes it late must not fail the comparison.  The row's id
    also shifts between two snapshots of one window (the write races the restore), so its removal
    is masked the same way."""
    return [
        line
        for line in lines
        if not (
            line[:1] in "+-"
            and line[1:].startswith("INSERT INTO `sys_logininfor`")
            and "'Login successful'" in line
        )
    ]


def state_diff(base: dict, cand: dict, anchor: datetime | None = None, parts=("db", "redis")) -> str | None:
    """The first difference in what the request changed, for the layers that record it.  The
    recorded lines are normalized again: a placeholder added since they were recorded applies to
    them too."""
    for part in parts:
        if part not in base:
            continue
        want, got = (
            without_login_log([normalize(line, anchor) for line in base[part]]),
            without_login_log(cand[part]),
        )
        if want != got:
            first = next(
                (f"{one[:200]!r} vs {two[:200]!r}" for one, two in zip(want, got) if one != two),
                f"{len(want)} lines vs {len(got)}",
            )
            return f"{part}: {first}"
    return None


def run_write(args, requests: list[tuple[dict, str, str, dict]]) -> dict:
    """One restored database and one fresh login per case.  A record holds the response and the
    changes relative to the state right after the login, so the login's own rows stay out."""
    results = {}
    masks = column_masks()
    for ep, method, path, case in requests:
        key = f"{method} {path} [{case.get('name', 'default')}]"
        if not args.no_restore:
            reset_state(args.db, args.redis_db, args.redis_port)
        common = {"module": ep.get("module"), "java_method": ep.get("java_method"), "stub": is_stub(ep)}
        with httpx.Client(base_url=args.target, timeout=60, trust_env=False) as client:
            try:
                headers = case_headers(case)
                if not case.get("anonymous"):
                    logins = login_log_rows(args.db)
                    headers["Authorization"] = (
                        f"Bearer {login(client, args.redis_db, args.redis_port, args.password)}"
                    )
                    await_login_log(args.db, logins)
                time.sleep(SETTLE_SECONDS)
                before = snapshot_state(args.db, args.redis_db, args.redis_port, masks)
                target = f"{path}?{case['query']}" if case.get("query") else path
                case = with_captcha(case, args.redis_db, args.redis_port)
                response = call(client, method, target, headers=headers, **payload(case))
                time.sleep(SETTLE_SECONDS)
                after = snapshot_state(args.db, args.redis_db, args.redis_port, masks)
                db_change = changed(before[0], after[0])
                variants = (
                    variants_of(client, method, target, headers, case, response, db_change, args.samples)
                    if args.command == "record"
                    else []
                )
            except httpx.HTTPError as error:
                results[key] = {**common, "error": str(error)}
                continue
        results[key] = {
            **common,
            **response,
            "db": db_change,
            "redis": changed(before[1], after[1]),
        }
        if len(variants) > 1:
            results[key]["variants"] = variants
    return results


def with_captcha(case: dict, redis_db: int, redis_port: int) -> dict:
    """A case that names a captcha: the answer is put in the cache under a fresh uuid, and "$captcha"
    in the body's uuid and code fields is replaced by them."""
    answer = case.get("captcha")
    if answer is None:
        return case
    uuid = uuid4().hex
    harness_redis(redis_db, redis_port).set(f"captcha_codes:{uuid}", json.dumps(answer), ex=600)
    return {
        **case,
        "body": {
            key: (uuid if key == "uuid" else answer) if value == "$captcha" else value
            for key, value in case["body"].items()
        },
    }


def variants_of(client, method, path, headers, case, response, db_change, samples: int) -> list[str]:
    """The messages a refused request body can get.  When several fields are invalid the Java
    backend answers one of the messages at random (its violations are iterated from a HashSet), so
    the request is repeated `samples` times and every message is collected.  Only a refused JSON
    body that changed nothing is repeated."""
    body = response.get("json")
    if (
        not samples
        or "body" not in case
        or db_change
        or not isinstance(body, dict)
        or body.get("code") != 500
    ):
        return []
    seen = {body.get("msg")}
    for _ in range(samples):
        again = call(client, method, path, headers=headers, **payload(case)).get("json")
        if isinstance(again, dict):
            seen.add(again.get("msg"))
    return sorted(str(message) for message in seen)


@functools.cache
def stub_keys() -> set[str]:
    """``"METHOD /path"`` of every endpoint whose action is still a stub, from docs/inventory/stubs.txt."""
    keys = set()
    for line in (ROOT / "docs/inventory/stubs.txt").read_text(encoding="utf-8").splitlines():
        head = line.split("\t")[0].split(" ", 2)
        if len(head) == 3 and head[0].isdigit():
            keys.add(f"{head[1]} {head[2]}")
    return frozenset(keys)


def is_stub(endpoint: dict) -> bool:
    return bool(endpoint) and endpoint["key"].split(" ", 1)[1] in stub_keys()


def call(client: httpx.Client, method: str, path: str, headers: dict | None = None, **payload) -> dict:
    response = client.request(method, path, headers=headers, **payload)
    sheet = None
    if xlsx_capture.is_xlsx(response.content):
        try:
            # through JSON, as the baseline is stored: tuples become lists, keys become text
            sheet = json.loads(json.dumps(xlsx_capture.capture(response.content), ensure_ascii=False))
        except Exception as error:  # a body that starts like a workbook but is not one
            sheet = {"error": f"{type(error).__name__}: {error}"[:200]}
    try:
        body = response.json()
    except ValueError:
        body = None
    result = {
        "status": response.status_code,
        "headers": {k.lower(): v for k, v in response.headers.items() if k.lower() not in UNSTABLE_HEADERS},
        "json": body,
        "text": None if body is not None else response.text[:400],
        "at": datetime.now().astimezone().isoformat(),  # when its timestamps were made
    }
    if sheet is not None:
        result["sheet"] = sheet
    return result


def _uploaded(match: re.Match, anchor: datetime | None = None) -> str:
    """The name of a file stored during the run without its moment and counter; another day's
    name stays as it is."""
    try:
        if _recent(datetime.strptime(match.group(2), "%Y%m%d%H%M%S"), anchor):
            return f"{match.group(1)}<uploaded>{match.group(3)}"
    except ValueError:
        pass
    return match.group(0)


def _downloaded(match: re.Match, anchor: datetime | None = None) -> str:
    """The Content-Disposition of a file downloaded during the run, without its moment; a name
    that carries another day's moment stays as it is."""
    try:
        if _recent_epoch_millis(int(match.group(2)), anchor):
            return f"{match.group(1)}<epoch-ms>"
    except ValueError:
        pass
    return match.group(0)


def _recent(moment: datetime, anchor: datetime | None = None) -> bool:
    """Whether a timestamp was made while the backend ran: within RECENT_SECONDS of now, or of
    `anchor`, the moment a recorded response was made (a baseline must not age out)."""
    if anchor is None:
        now = datetime.now(moment.tzinfo) if moment.tzinfo else datetime.now()
    else:  # the recording time, a zone-aware datetime, in the moment's own terms
        now = anchor.astimezone(moment.tzinfo) if moment.tzinfo else anchor.replace(tzinfo=None)
    shift = timedelta(hours=APP_UTC_OFFSET_HOURS)
    return any(abs((now - (moment + k * shift)).total_seconds()) < RECENT_SECONDS for k in (0, 1))


def _recent_epoch_millis(value: int, anchor: datetime | None = None) -> bool:
    if not 1_000_000_000_000 < value < 10_000_000_000_000:
        return False
    return _recent(datetime.fromtimestamp(value / 1000), anchor)


def scrub(value, anchor: datetime | None = None):
    if isinstance(value, dict):
        # INFO's errorstat_* counters appear as the Redis server meets errors, so they differ from a
        # baseline recorded before one happened
        return {
            k: "<volatile>" if k in VOLATILE else scrub(v, anchor)
            for k, v in value.items()
            if not k.startswith("errorstat_")
        }
    if isinstance(value, list):
        return [scrub(v, anchor) for v in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and _recent_epoch_millis(value, anchor):
        return "<epoch-ms>"
    if isinstance(value, str):
        iso, plain = ISO_TS.match(value), PLAIN_TS.match(value)
        if iso:
            try:
                if _recent(datetime.fromisoformat(value), anchor):
                    return "<ts>" + (".f" if iso.group(2) else "") + (iso.group(3) or "")
            except ValueError:
                return value
        if plain:
            try:
                if _recent(datetime.fromisoformat(value), anchor):
                    return "<ts>"
            except ValueError:
                return value
        masked = JAR_PATH.sub(
            "jar:file:<jar>!/BOOT-INF/lib/", OAUTH_STATE.sub(r"\1=<volatile>", DB_NAME.sub("<db>", value))
        )
        masked = AUTHORIZE_CODE.sub("<code>", MQTT_CREDENTIAL.sub("<mqtt>", masked))
        masked = UPLOADED_NAME.sub(
            lambda match: _uploaded(match, anchor), BCRYPT_IN_TEXT.sub("<bcrypt>", masked)
        )
        masked = LOGIN_TOKEN_KEY.sub(r"\1<token>", masked)
        masked = DISPOSITION_MILLIS.sub(lambda match: _downloaded(match, anchor), masked)
        masked = PROFILE_DIR_NAME.sub(r"\1<profile-dir>", masked)
        masked = UPLOAD_DAY.sub(r"\1<month>/<day>", masked)
        masked = BOUNDARY_IN_TYPE.sub(r"\1<boundary>", MULTIPART_BOUNDARY.sub(r"\1<boundary>", masked))
        return PORT.sub(":<port>", masked)
    return value


def kind(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "list"
    return "dict"


def _rows_appended(extra: list, base: dict) -> bool:
    """The extra keys are rows appended after the recorded ones: all numbered, every one past the
    last recorded number (a scheduler's firing between the restore and the request writes rows)."""
    if not extra or not all(str(key).isdigit() for key in extra):
        return False
    last = max((int(key) for key in base if str(key).isdigit()), default=None)
    return last is not None and all(int(key) > last for key in extra)


def first_diff(
    base,
    cand,
    path: str = "$",
    shape_only: bool = False,
    unordered: bool = False,
    drawn: bool = False,
    appended: bool = False,
) -> str | None:
    """First difference, including key order.  In shape mode values are ignored; unordered drops
    the key order too; with ``drawn``, a data value of the generated-number shape is a draw; with
    ``appended``, numbered rows past the last recorded one are accepted and the rest compared."""
    if kind(base) != kind(cand):
        return f"{path}: {kind(base)} vs {kind(cand)}"
    if isinstance(base, dict):
        missing = [k for k in base if k not in cand]
        extra = [k for k in cand if k not in base]
        if missing or (extra and not (appended and _rows_appended(extra, base))):
            return f"{path}: keys differ ({f'missing {missing}' if missing else f'extra {extra}'}): {list(base)} vs {list(cand)}"
        if not unordered and list(base) != [k for k in cand if k in base]:
            return f"{path}: keys differ (order): {list(base)} vs {list(cand)}"
        for key in base:
            diff = first_diff(base[key], cand[key], f"{path}.{key}", shape_only, unordered, drawn, appended)
            if diff:
                return diff
        return None
    if isinstance(base, list):
        if not shape_only and len(base) != len(cand):
            return f"{path}: length {len(base)} vs {len(cand)}"
        if base and cand:
            return first_diff(base[0], cand[0], f"{path}[0]", shape_only, unordered, drawn, appended)
        return None
    if shape_only:
        return None
    if base == cand:
        return None
    if (
        drawn
        and isinstance(base, str)
        and isinstance(cand, str)
        and GENERATED_DEVICE_NUMBER.fullmatch(base)
        and GENERATED_DEVICE_NUMBER.fullmatch(cand)
    ):
        return None  # GET /iot/device/generator draws its answer
    return f"{path}: {str(base)[:80]!r} vs {str(cand)[:80]!r}"


def header_diff(base: dict, cand: dict, anchor: datetime | None = None) -> str | None:
    for name, value in base.items():
        if name not in cand:
            return f"header {name}: missing in candidate"
        if scrub(value, anchor) != scrub(cand[name]):
            return f"header {name}: {value[:80]!r} vs {cand[name][:80]!r}"
    return None


def item_key(layer: str, item) -> str:
    """The baseline key of one pending request, plus the java method a filter may name (the
    --filter help promises both; the key alone cannot select one controller's routes)."""
    if layer == "write":
        ep, method, path, case = item
        return f"{method} {path} [{case.get('name', 'default')}] {ep.get('java_method', '')}"
    ep, method, path, extra = item[:4]
    return f"{request_key(method, path, extra)} {ep.get('java_method', '')}"


def run_layer(args, layer: str) -> dict:
    if not args.no_restore and layer != "write":  # the write layer restores before each case
        reset_state(args.db, args.redis_db, args.redis_port)
    # (endpoint, method, path, extra headers, authenticated); for the write layer (endpoint, method, path, case)
    if layer == "edge":
        requests = [({}, method, path, extra, authed) for method, path, extra, authed in EDGE_REQUESTS]
    elif layer == "write":
        requests = write_requests(load_endpoints(), load_cases())
    else:
        requests = [
            (ep, method, path, {}, layer == "authed")
            for ep, method, path in layer_requests(layer, load_endpoints())
        ]
    if args.filter:
        requests = [item for item in requests if args.filter in item_key(layer, item)]
    if layer == "write":
        return run_write(args, requests)
    with httpx.Client(base_url=args.target, timeout=30, trust_env=False) as client:
        auth = {}
        if layer in ("authed", "edge"):
            auth = {"Authorization": f"Bearer {login(client, args.redis_db, args.redis_port, args.password)}"}
        results = {}
        for ep, method, path, extra, authed in requests:
            key = request_key(method, path, extra)
            headers = {**auth, **extra} if authed else dict(extra)
            try:
                results[key] = {
                    "module": ep.get("module"),
                    "java_method": ep.get("java_method"),
                    "stub": is_stub(ep),
                    **call(client, method, path, headers=headers),
                }
            except httpx.HTTPError as error:
                results[key] = {"module": ep.get("module"), "error": str(error)}
    return results


def cmd_record(args) -> int:
    """Record a layer.  With --filter, only the matching requests are replayed and replaced in
    the existing baseline, so one unit's cases can be recorded on their own."""
    results = run_layer(args, args.layer)
    target = BASELINE / f"{args.layer}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if args.filter and target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        results = {
            key: value
            for key, value in {**previous, **results}.items()
            if args.filter not in key or key in results
        }
        results = dict(sorted(results.items()))
    target.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shapes = Counter(
        (
            r.get("status"),
            r["json"].get("code")
            if isinstance(r.get("json"), dict)
            else "non-json"
            if "json" in r
            else "error",
        )
        for r in results.values()
    )
    print(f"recorded {len(results)} responses to {target.relative_to(ROOT)}")
    for (status, code), n in shapes.most_common():
        print(f"  HTTP {status} code {code}: {n}")
    return 0


def _sorted_lists(value):
    """Every list, and every list inside a structure, sorted by its elements' canonical text: the
    comparison then asks for the same rows, not for the server's tie order."""
    if isinstance(value, list):
        return sorted(
            (_sorted_lists(item) for item in value), key=lambda item: json.dumps(item, sort_keys=True)
        )
    if isinstance(value, dict):
        return {key: _sorted_lists(item) for key, item in value.items()}
    return value


def cmd_compare(args) -> int:
    recorded = json.loads((BASELINE / f"{args.layer}.json").read_text(encoding="utf-8"))
    modes = load_modes()
    if args.filter:
        recorded = {k: v for k, v in recorded.items() if args.filter in k}
    results = run_layer(args, args.layer)
    verdicts = Counter()
    diffs = []
    stubs = []
    matched = []
    for key, base in recorded.items():
        mode = modes.get(key) or modes.get(key.rsplit(" [", 1)[0]) or "exact"
        anchor = datetime.fromisoformat(base["at"]) if base.get("at") else None
        if mode == "skip":
            verdicts["SKIP"] += 1
            continue
        if args.layer == "authed" and key in UNSENT_AUTHED:
            # never sent authenticated: no candidate answer exists; the other layers send it
            verdicts["SKIP"] += 1
            continue
        cand = results.get(key)
        if cand is None or "error" in cand:
            verdicts["ERROR"] += 1
            diffs.append((key, f"request failed: {(cand or {}).get('error', 'not probed')}"))
            continue
        if mode == "multiset":  # a list whose row order the server does not determine
            base = {**base, "json": _sorted_lists(base["json"])}
            cand = {**cand, "json": _sorted_lists(cand["json"])}
        diff, varied = None, False
        if base["status"] != cand["status"]:
            diff = f"HTTP {base['status']} vs {cand['status']}"
        elif base.get("sheet") is not None or cand.get("sheet") is not None:  # an Excel export
            diff = first_diff(
                scrub(base.get("sheet"), anchor), scrub(cand.get("sheet")), appended=mode == "append"
            )  # a cell may hold a clock value
            if diff:
                diff = f"xlsx{diff}"
        elif (base["json"] is None) != (cand["json"] is None):
            diff = "json vs non-json body"
        elif base["json"] is None:
            if scrub(base["text"], anchor) != scrub(cand["text"]):  # a multipart boundary is random
                diff = f"text {base['text'][:60]!r} vs {cand['text'][:60]!r}"
        else:
            recorded = base["json"]
            if (
                base.get("variants")
                and isinstance(cand["json"], dict)
                and cand["json"].get("msg") in base["variants"]
            ):
                recorded = {
                    **recorded,
                    "msg": cand["json"]["msg"],
                }  # one of the messages the Java backend may answer
                varied = recorded["msg"] != base["json"].get("msg")
            diff = first_diff(
                scrub(recorded, anchor),
                scrub(cand["json"]),
                shape_only=mode in ("shape", "runtime", "broker"),
                unordered=mode == "runtime",
                drawn=key.startswith("GET /iot/device/generator "),  # it draws its answer
                appended=mode == "append",
            )
        diff = diff or header_diff(base["headers"], cand["headers"], anchor)
        if mode == "broker":  # the broker's own keys come with the runtime (P4)
            diff = diff or state_diff(base, cand, anchor, parts=("db",))
        else:
            diff = diff or state_diff(base, cand, anchor)
        if not diff:
            matched.append(key)
        # a difference on an endpoint that is still a stub is the backlog, not a regression
        verdicts[
            ("MATCH" if diff is None else "STUB" if cand.get("stub") else "DIFF")
            + ("_SHAPE" if mode in ("shape", "runtime", "broker") else "")
            + ("_VARIANT" if varied and diff is None else "")
        ] += 1
        if diff:
            (stubs if cand.get("stub") else diffs).append((key, diff))
    print(
        f"{args.layer} vs {args.target}: " + ", ".join(f"{name}={n}" for name, n in sorted(verdicts.items()))
    )
    if args.verbose:
        for key in matched:
            print(f"  MATCH {key}")
    for key, diff in diffs[: args.max_diffs]:
        print(f"  DIFF {key}: {diff}")
    if len(diffs) > args.max_diffs:
        print(f"  ... {len(diffs) - args.max_diffs} more")
    if stubs:
        print(f"  {len(stubs)} on endpoints that are still stubs (tools/stubs.py)")
    return 1 if diffs else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["record", "compare"])
    parser.add_argument("--layer", default="anonymous", choices=["anonymous", "authed", "edge", "write"])
    parser.add_argument("--target", required=True, help="base URL, for example http://localhost:8091")
    parser.add_argument(
        "--db", default="fastbee_oracle", help="database the target uses; restored from the seed"
    )
    parser.add_argument("--redis-db", type=int, default=0, help="index in the harness Redis (port 6380)")
    parser.add_argument("--redis-port", type=int, default=HARNESS_REDIS[1], help="Redis port the target uses")
    parser.add_argument(
        "--no-restore", action="store_true", help="skip restoring the database and flushing Redis"
    )
    parser.add_argument("--password", default=TEST_PASSWORD, help="admin password on the target")
    parser.add_argument("--filter", help="substring of the request key or java method")
    parser.add_argument("--max-diffs", type=int, default=30)
    parser.add_argument("--verbose", action="store_true", help="also list the matching requests")
    parser.add_argument(
        "--samples",
        type=int,
        default=24,
        help="write layer, record: how often a refused JSON body that changed nothing is repeated to collect the messages the Java backend may answer",
    )
    args = parser.parse_args()
    return {"record": cmd_record, "compare": cmd_compare}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
