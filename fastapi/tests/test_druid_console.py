"""The Druid console equivalent: the stats it keeps and the guard it answers behind.

The Java backend serves druid's stat-view-servlet at ``/druid/*`` behind its own login
(application.yml's ``loginUsername``/``loginPassword``); the port answers the same paths
with its own page and JSON, fed by ``Stats`` — the pool through SQLAlchemy's events, every
statement through ``db.execute`` merged by shape (``merge-sql``), the wall filter's refusals
at its two raising sites.
"""

from __future__ import annotations

import asyncio

from fastbee.db.druid_console import COOKIE, Stats, handle, login, shape


def test_shape_merges_literals_and_spaces() -> None:
    assert shape("SELECT * FROM sys_user WHERE id = 42 AND name = 'admin'") == (
        "SELECT * FROM sys_user WHERE id = ? AND name = ?"
    )
    assert shape("SELECT  *\n  FROM  t") == shape("SELECT * FROM t")
    assert len(shape("SELECT " + "x" * 500)) <= 200


def test_stats_records_sql_rows_and_errors() -> None:
    stats = Stats()
    stats.record_sql("SELECT * FROM sys_user WHERE id = 1", 12.0, error=False)
    stats.record_sql("SELECT * FROM sys_user WHERE id = 2", 30.0, error=False)
    stats.record_sql("SELECT * FROM sys_dept", 5000.0, error=False)  # slow
    stats.record_sql("SELECT * FROM sys_user WHERE id = 3", 8.0, error=True)
    data = stats.sql_rows()["content"]["rows"]
    assert data[0]["sql"] == "SELECT * FROM sys_dept"  # ordered by total time: the slow one leads
    assert data[0]["slowCount"] == 1
    user = next(row for row in data if "sys_user" in row["sql"])
    assert user["count"] == 3
    assert user["errorCount"] == 1
    assert user["totalMillis"] == 50.0
    assert user["maxMillis"] == 30.0
    source = stats.datasource({"host": "h", "port": 3308, "database": "db", "user": "root"})["content"]["DataSourceList"][0]
    assert source["executeCount"] == 4 and source["errorCount"] == 1 and source["slowCount"] == 1


def test_stats_pool_counters_and_wall() -> None:
    stats = Stats()
    stats.passed = 7
    stats.record_refusal("UPDATE t    WHERE id=?")
    stats.record_refusal("DROP TABLE x")
    wall = stats.wall()["content"]
    assert wall["checkCount"] == 9  # passed + refused, as Druid's checkCount
    assert wall["refusedCount"] == 2
    assert wall["lastRefusedText"] == "DROP TABLE x"


def test_login_accepts_configured_credentials_only() -> None:
    assert login("fastbee", "fastbee") is not None
    assert login("fastbee", "wrong") is None
    assert login("", "") is None


def _scope(path: str, method: str = "GET", cookie: str | None = None, body: bytes = b"") -> dict:
    headers = [(b"host", b"localhost")]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    if body:
        headers.append((b"content-type", b"application/x-www-form-urlencoded"))
    return {"type": "http", "path": path, "method": method, "headers": headers}, body


class _Reply:
    def __init__(self) -> None:
        self.start: dict | None = None
        self.body = b""

    async def __call__(self, message: dict) -> None:
        if message["type"] == "http.response.start":
            self.start = message
        else:
            self.body += message.get("body", b"")

    @property
    def status(self) -> int:
        return self.start["status"] if self.start else 0

    def header(self, name: str) -> str | None:
        for key, value in self.start["headers"]:
            if key.decode() == name:
                return value.decode()
        return None


def _run(scope: dict, body: bytes = b"") -> _Reply:
    reply = _Reply()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    asyncio.run(handle(scope, receive, reply))
    return reply


def test_paths_outside_druid_are_not_handled() -> None:
    scope, _ = _scope("/system/user/list")
    assert asyncio.run(handle(scope, None, None)) is False


def test_login_page_and_failed_login() -> None:
    reply = _run(*_scope("/druid/login.html"))
    assert reply.status == 200
    assert b"loginUsername" in reply.body
    bad = _run(*_scope("/druid/login", "POST", body=b"loginUsername=fastbee&loginPassword=nope"))
    assert bad.status == 200 and "用户名或密码错误".encode() in bad.body


def test_json_requires_login_and_login_grants_it() -> None:
    denied = _run(*_scope("/druid/sql.json"))
    assert denied.status == 401
    ok = _run(*_scope("/druid/login", "POST", body=b"loginUsername=fastbee&loginPassword=fastbee"))
    assert ok.status == 200  # the navigation is a relative-URL page, it must survive the dev proxy
    set_cookie = ok.header("set-cookie")
    assert set_cookie and set_cookie.startswith(COOKIE + "=") and "Path=/" in set_cookie
    token = set_cookie.split("=", 1)[1].split(";")[0]
    data = _run(*_scope("/druid/sql.json", cookie=f"{COOKIE}={token}"))
    assert data.status == 200 and b'"ResultCode": 200' in data.body
    page = _run(*_scope("/druid/login.html", cookie=f"{COOKIE}={token}"))
    assert b"Druid Monitor" in page.body and b"loginUsername" not in page.body


def test_logout_clears_the_session() -> None:
    token = login("fastbee", "fastbee")
    granted = _run(*_scope("/druid/sql.json", cookie=f"{COOKIE}={token}"))
    assert granted.status == 200
    _run(*_scope("/druid/logout.html", cookie=f"{COOKIE}={token}"))
    reply = _run(*_scope("/druid/sql.json", cookie=f"{COOKIE}={token}"))
    assert reply.status == 401


def test_unknown_druid_path_is_404_and_root_navigates() -> None:
    assert _run(*_scope("/druid/css/style.css")).status == 404
    root = _run(*_scope("/druid"))
    assert root.status == 200 and b"login.html" in root.body
