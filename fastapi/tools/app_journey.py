#!/usr/bin/env python3
"""The app-side journey on both backends: the real-data paths the conformance layers cannot
reach.  The layers only request path id 1 with empty bodies, so this runs the language CRUD and
its export, the preferences of the seeded user, a social platform configured through
POST /iot/platform and the third-party login it unlocks (render, callback, the bind ids over
Redis, the bind login and register), and the WeChat endpoints against valid-shaped and empty
bodies, on the oracle and on the candidate, each from a restored seed, and compares every
response (status, headers, body with its key order), the xlsx exports, the rows of the tables
the flows touch and the Redis keys they leave behind.  Values drawn at run time (the state of an
authorize url, the md5 bind and error ids, tokens, the moment a row was written) are masked.

Usage (from the fastapi/ project dir, with both backends running):
    uv run python tools/app_journey.py                 # restores fastbee_oracle and fastbee_candidate
    uv run python tools/app_journey.py --no-restore    # the databases are already at the seed

The exit status is 1 when anything differs.  Both sides' responses are kept under .run/app-journey/.
"""

from __future__ import annotations

import argparse
import hashlib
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

OUT = Path(__file__).resolve().parent.parent / ".run/app-journey"
# base URL, index of the harness Redis, MySQL database
SIDES = {
    "oracle": ("http://localhost:8091", 0, "fastbee_oracle"),
    "candidate": ("http://localhost:8090", 1, "fastbee_candidate"),
}
HOP = {"date", "server", "connection", "transfer-encoding", "content-length", "keep-alive", "x-powered-by"}
STAMP = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
HEX32 = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
BCRYPT = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")
JWT = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# java.util.Date.toString(), the text an Excel cell carries for a Date column without a format
JAVA_DATE = re.compile(r"[A-Z][a-z]{2} [A-Z][a-z]{2} \d{2} \d{2}:\d{2}:\d{2} (?:CST|CDT) \d{4}")
# a query parameter the run drew: the state of an authorize url, the ids behind errorId,
# bindId and wxBindMsgId, the millis of a qr state
DRAWN_PARAM = re.compile(r"((?:state|errorId|bindId|wxBindMsgId)=[^&]+)")
MILLIS = re.compile(r"\b1[0-9]{12}\b")

# the values planted on both sides, fixed so the keys compare exactly
CAPTCHA_UUID = "journey-captcha-uuid"
CAPTCHA = "1234"
BIND_UUID = "journey-bind-uuid"
BIND_SOURCE = "wechat_open_mobile"
BIND_ID = hashlib.md5((BIND_UUID + BIND_SOURCE).encode()).hexdigest()
BIND_ID_REGISTER = hashlib.md5(("journey-bind-uuid2" + BIND_SOURCE).encode()).hexdigest()
LOGIN_ID = "journey-login-id"
ERROR_ID_OK = "journey-error-id-ok"  # the getWxBindMsg "绑定成功" answer
ERROR_ID_FAIL = "journey-error-id-fail"
PLATFORM_ID = 1  # iot_social_platform is empty in the seed, the first insert takes 1
SOCIAL_ID_1 = 300  # the seed holds ids 1 to 210, the plants go above them
SOCIAL_ID_2 = 301
MOBILE_PLATFORM_ID = 2  # the wechat_open_mobile row comes after the web one
MINI_PLATFORM_ID = 3
WEB_BIND_PLATFORM_ID = 4
NEW_USERNAME = "journeyuser"
NEW_PHONE = "13800001234"

TABLES = (
    "app_language",
    "app_preferences",
    "iot_social_platform",
    "iot_social_user",
    "sys_user",
    "sys_user_role",
    "sys_logininfor",
)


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


def mask(text: str) -> str:
    out = STAMP.sub("<ts>", text)
    out = JAVA_DATE.sub("<java-date>", out)
    out = BCRYPT.sub("<bcrypt>", out)
    out = JWT.sub("<jwt>", out)
    out = UUID.sub("<uuid>", out)
    out = DRAWN_PARAM.sub(r"\1<drawn>", out)
    out = HEX32.sub("<md5>", out)
    out = MILLIS.sub("<millis>", out)
    return out


def mask_json(value):
    if isinstance(value, dict):
        return {key: mask_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [mask_json(item) for item in value]
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, int) and 1_000_000_000_000 < value < 10_000_000_000_000:
        return "<millis>"  # an epoch the run drew: a login_time, a qr state
    return value


ORDER_BY = {
    "app_preferences": "user_id, id",
    "iot_social_platform": "social_platform_id",
    "iot_social_user": "social_user_id",
    "sys_user": "user_id",
    "sys_user_role": "user_id, role_id",
    "sys_logininfor": "info_id",
}


def dump(database: str) -> dict:
    out = {}
    for table in TABLES:
        order = ORDER_BY.get(table, "id")
        out[table] = mask_json(jsonable(db_rows(database, f"SELECT * FROM {table} ORDER BY {order}")))
    return out


def redis_keys(side: str, redis_db: int) -> dict:
    """The keys the flows leave, their names normalized where the run drew them, their values
    with the session's volatile fields dropped."""
    import redis

    client = redis.Redis(host="localhost", port=6380, db=redis_db)
    try:
        out: dict[str, list] = {}
        for raw in sorted(client.keys("*")):
            name = raw.decode()
            shown = HEX32.sub("<md5>", name)
            shown = re.sub(r"login_tokens:[0-9a-f-]{36}", "login_tokens:<uuid>", shown)
            shown = re.sub(r"captcha_codes:[0-9a-f-]{36}", "captcha_codes:<uuid>", shown)
            value = client.get(raw)
            if value is None:
                out.setdefault(shown, []).append(None)
                continue
            try:
                parsed = json.loads(value)
            except ValueError:
                out.setdefault(shown, []).append(mask(value.decode("utf-8", "replace")))
                continue
            if isinstance(parsed, dict):
                parsed.pop("loginTime", None)
                parsed.pop("expireTime", None)
                parsed.pop("token", None)
                parsed.pop("uuid", None)  # a BindIdValue the run drew
            out.setdefault(shown, []).append(mask_json(parsed))
        return out
    finally:
        client.close()


def plant(side_database: str, redis_db: int, admin_password_hash: str) -> None:
    """The rows and Redis values both sides need before the run, identical by value."""
    db_rows(
        side_database,
        "INSERT INTO iot_social_user (social_user_id, uuid, source, open_id, union_id, source_client, "
        "create_time, create_by, del_flag, status) VALUES "
        f"({SOCIAL_ID_1}, '{BIND_UUID}', '{BIND_SOURCE}', 'journey-open-id', 'journey-union-id', "
        "'wechat_open_mobile', '2026-01-01 00:00:00', 'System', '0', '0'), "
        f"({SOCIAL_ID_2}, 'journey-bind-uuid2', '{BIND_SOURCE}', 'journey-open-id-2', 'journey-union-id-2', "
        "'wechat_open_mobile', '2026-01-01 00:00:00', 'System', '0', '0')",
    )
    import redis

    client = redis.Redis(host="localhost", port=6380, db=redis_db)
    try:
        client.set(f"captcha_codes:{CAPTCHA_UUID}", json.dumps(CAPTCHA))
        client.set("captcha_codes:", json.dumps(CAPTCHA))  # the register's empty uuid
        client.set(
            f"login:bind:user:{BIND_ID}",
            json.dumps(
                {
                    "@type": "com.fastbee.iot.model.login.BindIdValue",
                    "source": BIND_SOURCE,
                    "uuid": BIND_UUID,
                }
            ),
        )
        client.set(
            f"login:bind:user:{BIND_ID_REGISTER}",
            json.dumps(
                {
                    "@type": "com.fastbee.iot.model.login.BindIdValue",
                    "source": BIND_SOURCE,
                    "uuid": "journey-bind-uuid2",
                }
            ),
        )
        client.set(
            f"login:social:user:{LOGIN_ID}",
            json.dumps(
                {
                    "@type": "com.fastbee.iot.model.login.LoginIdValue",
                    "password": admin_password_hash,
                    "username": "admin",
                }
            ),
        )
        client.set(f"login:error:msg:{ERROR_ID_OK}", json.dumps("绑定成功"))
        client.set(f"login:error:msg:{ERROR_ID_FAIL}", json.dumps("绑定失败"))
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
    admin_hash = db_rows(database, "SELECT password FROM sys_user WHERE user_id = 1")[0]["password"]
    plant(database, redis_db, admin_hash)

    def call(name: str, method: str, path: str, body=None, authed: bool = True) -> dict:
        extra = {"Content-Type": "application/json"} if body is not None else {}
        auth = headers if authed else {}
        content = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        response = client.request(method, path, headers={**auth, **extra}, content=content)
        location = response.headers.get("location")
        entry = {
            "status": response.status_code,
            "headers": {
                k.lower(): mask(v)
                for k, v in response.headers.items()
                if k.lower() not in HOP
            },
        }
        if location is not None:
            entry["location"] = mask(location)
        if xlsx_capture.is_xlsx(response.content):
            entry["xlsx"] = xlsx_capture.capture(response.content)
        else:
            try:
                entry["json"] = response.json()
            except ValueError:
                entry["text"] = response.text[:400]
        record["steps"].append({"name": name, "method": method, "path": path, **entry})
        return entry

    # ---------------------------------------------------------------- the language CRUD
    call("language_list", "GET", "/app/language/list?pageNum=1&pageSize=10")
    call("language_list_like", "GET", "/app/language/list?langName=English")
    for language_id in (2, 3, 4):
        call(f"language_get_{language_id}", "GET", f"/app/language/{language_id}")
    call(
        "language_add",
        "POST",
        "/app/language",
        {"language": "fr-FR", "country": "法国", "timeZone": "UTC+1", "langName": "Français"},
    )
    call("language_get_new", "GET", "/app/language/5")
    call(
        "language_edit",
        "PUT",
        "/app/language",
        {"id": 5, "language": "fr-FR", "country": "France", "timeZone": "UTC+1", "langName": "Français2"},
    )
    call("language_export", "POST", "/app/language/export")
    call("language_delete_new", "DELETE", "/app/language/5")
    call("language_get_deleted", "GET", "/app/language/5")

    # ---------------------------------------------------------------- the seeded user's preferences
    call("preferences_get_1", "GET", "/app/preferences/1")
    call("preferences_list", "GET", "/app/preferences/list?pageNum=1&pageSize=10")
    call(
        "preferences_edit",
        "PUT",
        "/app/preferences",
        {"id": 1, "userId": 1, "language": "en-US", "timeZone": "UTC+8"},
    )
    call("preferences_get_after_edit", "GET", "/app/preferences/1")
    call(
        "preferences_add_or_update",
        "POST",
        "/app/preferences/addOrUpdate",
        {"language": "zh-CN", "timeZone": "UTC+8"},
    )
    call("preferences_export", "POST", "/app/preferences/export")

    # ---------------------------------------------------------------- a social platform configured
    call(
        "platform_add",
        "POST",
        "/iot/platform",
        {
            "platform": "wechat_open_web",
            "status": "0",
            "clientId": "journey-client-id",
            "secretKey": "journey-secret",
            "redirectUri": "https://localhost:1024/auth/callback/wechat_open_web",
            "bindUri": "http://localhost:1024/bind?bindId=",
            "redirectLoginUri": "http://localhost:1024/login?loginId=",
            "errorMsgUri": "http://localhost:1024/error?errorId=",
        },
    )
    rows = db_rows(database, f"SELECT * FROM iot_social_platform WHERE social_platform_id = {PLATFORM_ID}")
    assert rows, "the platform insert did not take"
    call("platform_list", "GET", "/iot/platform/list?pageNum=1&pageSize=10")
    call("platform_get", "GET", f"/iot/platform/{PLATFORM_ID}")
    call("platform_export", "POST", "/iot/platform/export")
    call(
        "platform_edit",
        "PUT",
        "/iot/platform",
        {
            "socialPlatformId": PLATFORM_ID,
            "platform": "wechat_open_web",
            "status": "0",
            "clientId": "journey-client-id-2",
            "secretKey": "journey-secret-2",
            "redirectUri": "https://localhost:1024/auth/callback/wechat_open_web",
            "bindUri": "http://localhost:1024/bind?bindId=",
            "redirectLoginUri": "http://localhost:1024/login?loginId=",
            "errorMsgUri": "http://localhost:1024/error?errorId=",
        },
    )

    # ---------------------------------------------------------------- the third-party login
    call("render", "GET", "/auth/render/wechat_open_web")
    call("render_unknown_source", "GET", "/auth/render/not_a_platform")
    call("render_unconfigured", "GET", "/auth/render/qq_open_web")
    call("callback", "GET", "/auth/callback/wechat_open_web?code=journey-code&state=journey-state")
    call("callback_no_code", "GET", "/auth/callback/wechat_open_web?state=journey-state")
    call("callback_nothing", "GET", "/auth/callback/wechat_open_web")
    call("social_login_missing", "GET", "/auth/login/no-such-login-id")
    call("social_login", "GET", f"/auth/login/{LOGIN_ID}")
    call("check_bind_id_missing", "GET", "/auth/checkBindId/no-such-bind-id")
    call("check_bind_id", "GET", f"/auth/checkBindId/{BIND_ID}")
    call("get_error_msg_missing", "GET", "/auth/getErrorMsg/no-such-error-id")
    call("get_error_msg_ok", "GET", f"/auth/getErrorMsg/{ERROR_ID_OK}")
    call("get_error_msg_fail", "GET", f"/auth/getErrorMsg/{ERROR_ID_FAIL}")
    call(
        "bind_login_wrong_password",
        "POST",
        "/auth/bind/login",
        {
            "username": "admin",
            "password": "wrong-password",
            "code": CAPTCHA,
            "uuid": CAPTCHA_UUID,
            "bindId": BIND_ID,
        },
    )
    call(
        "bind_login",
        "POST",
        "/auth/bind/login",
        {
            "username": "admin",
            "password": "admin123",
            "code": CAPTCHA,
            "uuid": CAPTCHA_UUID,
            "bindId": BIND_ID,
        },
    )
    call(
        "bind_register",
        "POST",
        "/auth/bind/register",
        {
            "username": NEW_USERNAME,
            "password": "journey123",
            "phonenumber": NEW_PHONE,
            "code": CAPTCHA,
            "uuid": CAPTCHA_UUID,
            "bindId": BIND_ID_REGISTER,
        },
    )

    # ---------------------------------------------------------------- the WeChat endpoints
    call(
        "mobile_platform_add",
        "POST",
        "/iot/platform",
        {"platform": "wechat_open_mobile", "status": "0", "clientId": "journey-mobile-id", "secretKey": "journey-mobile-secret"},
    )
    call("mobile_login_empty", "POST", "/wechat/mobileLogin", {})
    call(
        "mobile_login",
        "POST",
        "/wechat/mobileLogin",
        {
            "code": "journey-code",
            "openId": "journey-open-id",
            "unionId": "journey-union-id",
            "accessToken": "journey-access-token",
            "expiresIn": 7200,
            "refreshToken": "journey-refresh-token",
        },
    )
    call(
        "mobile_login_again",
        "POST",
        "/wechat/mobileLogin",
        {
            "code": "journey-code-2",
            "openId": "journey-open-id",
            "unionId": "journey-union-id",
            "accessToken": "journey-access-token-2",
            "expiresIn": 7200,
            "refreshToken": "journey-refresh-token-2",
        },
    )
    call(
        "mini_platform_add",
        "POST",
        "/iot/platform",
        {"platform": "wechat_open_mini_program", "status": "0", "clientId": "journey-mini-id", "secretKey": "journey-mini-secret"},
    )
    call("mini_login_empty", "POST", "/wechat/miniLogin", {})
    call("mini_login", "POST", "/wechat/miniLogin", {"phoneCode": "journey-phone-code"})
    call("bind_empty", "POST", "/wechat/bind", {})
    call(
        "bind_mini_no_code",
        "POST",
        "/wechat/bind",
        {"sourceClient": "wechat_open_mini_program"},
    )
    call(
        "bind_mini",
        "POST",
        "/wechat/bind",
        {"sourceClient": "wechat_open_mini_program", "code": "journey-mini-code"},
    )
    call(
        "bind_mobile",
        "POST",
        "/wechat/bind",
        {"sourceClient": "wechat_open_mobile", "openId": "journey-open-id", "unionId": "journey-union-id"},
    )
    call(
        "bind_mobile_again",
        "POST",
        "/wechat/bind",
        {"sourceClient": "wechat_open_mobile", "openId": "journey-open-id", "unionId": "journey-union-id"},
    )
    call("cancel_bind_empty", "POST", "/wechat/cancelBind", {})
    call("cancel_bind_sms", "POST", "/wechat/cancelBind", {"verifyType": 2})
    call(
        "cancel_bind_wrong_password",
        "POST",
        "/wechat/cancelBind",
        {"verifyType": 1, "password": "wrong-password"},
    )
    call("get_wx_bind_qr_unconfigured", "GET", "/wechat/getWxBindQr")
    call(
        "web_bind_platform_add",
        "POST",
        "/iot/platform",
        {"platform": "wechat_open_web_bind", "status": "0", "clientId": "journey-bind-client", "secretKey": "journey-bind-secret"},
    )
    call("get_wx_bind_qr", "GET", "/wechat/getWxBindQr")
    call("wx_bind_callback_bare", "GET", "/wechat/wxBind/callback")
    call("wx_bind_callback_no_wx_bind_id", "GET", "/wechat/wxBind/callback?code=journey-code&state=x")
    call("get_wx_bind_msg_missing", "GET", "/wechat/getWxBindMsg")
    call("get_wx_bind_msg_ok", "GET", f"/wechat/getWxBindMsg?wxBindMsgId={ERROR_ID_OK}")
    call("get_wx_bind_msg_fail", "GET", f"/wechat/getWxBindMsg?wxBindMsgId={ERROR_ID_FAIL}")
    call(
        "cancel_bind_password",
        "POST",
        "/wechat/cancelBind",
        {"verifyType": 1, "password": "admin123"},
    )

    # ---------------------------------------------------------------- cleanups over the added rows
    call(
        "platform_delete",
        "DELETE",
        "/iot/platform/{},{},{},{}".format(PLATFORM_ID, MOBILE_PLATFORM_ID, MINI_PLATFORM_ID, WEB_BIND_PLATFORM_ID),
    )
    call("platform_list_after", "GET", "/iot/platform/list?pageNum=1&pageSize=10")
    call("language_list_after", "GET", "/app/language/list?pageNum=1&pageSize=10")

    import time

    time.sleep(2)  # the async login log rows go through a delayed executor
    record["db"] = dump(database)
    record["redis"] = redis_keys(side, redis_db)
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
    headers = [step.get("headers", {}) for step in (oracle, candidate)]
    if headers[0] != headers[1]:
        issues.append(f"headers {headers[0]} != {headers[1]}")
    if "location" in oracle or "location" in candidate:
        if oracle.get("location") != candidate.get("location"):
            issues.append(f"location {oracle.get('location')!r} != {candidate.get('location')!r}")
    if "json" in oracle or "json" in candidate:
        issues += diff_json(norm(mask_json(oracle.get("json"))), norm(mask_json(candidate.get("json"))))
    if "text" in oracle or "text" in candidate:
        issues += diff_json(mask(oracle.get("text") or ""), mask(candidate.get("text") or ""))
    if "xlsx" in oracle or "xlsx" in candidate:
        issues += diff_json(norm(mask_json(oracle.get("xlsx"))), norm(mask_json(candidate.get("xlsx"))))
    return issues


def report(label: str, issues: list[str], status: str = "") -> int:
    print(f"{'DIFF' if issues else 'ok  '} {label:36s} {status}")
    for issue in issues[:12]:
        print("      ", issue[:400])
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
        only_o = sorted(set(oracle_redis) - set(candidate_redis))
        only_c = sorted(set(candidate_redis) - set(oracle_redis))
        issues.append(f"keys only in the oracle {only_o} | only in the candidate {only_c}")
    for key in sorted(set(oracle_redis) & set(candidate_redis)):
        left, right = sorted(oracle_redis[key], key=str), sorted(candidate_redis[key], key=str)
        if left != right:
            issues.append(f"{key}: {str(left)[:160]!r} != {str(right)[:160]!r}")
    problems += report("redis keys", issues)
    print(f"\n{'MATCH' if not problems else 'DIFF'}: {problems} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
