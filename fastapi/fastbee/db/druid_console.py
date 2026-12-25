"""The Druid monitoring console's equivalent, at the servlet's paths (``/druid/*``).

The Java backend serves druid 1.2.23's stat-view-servlet here (``/druid/login.html``, a
login form with the ``loginUsername``/``loginPassword`` of application.yml, then the console
with its tabs). The port serves its own page with the same purpose and guard: the same
credentials, a cookie session of its own, and the three tabs the port has data for —
数据源 (the master pool), SQL监控 (every statement through ``db.execute``, merged by SQL
shape as ``merge-sql`` does), 防火墙 (the wall filter's checks and refusals). Druid's
Web应用/URI监控/Spring监控 count the servlet world the port does not have; they have no tabs
here. The HTML is this port's, not Kaptcha-rippled Druid's: the front end only iframes
``/druid/login.html``, so the page renders inside the 数据监控 menu either way.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from typing import Any
from urllib.parse import parse_qs

LOGIN_USER = os.environ.get("FASTBEE_DRUID_USER", "fastbee")
LOGIN_PASSWORD = os.environ.get("FASTBEE_DRUID_PASSWORD", "fastbee")

COOKIE = "DRUID_CONSOLE_TOKEN"
SLOW_SQL_MILLIS = 1000.0  # application-dev.yml slow-sql-millis

# the login sessions of this process; a restart signs the user out, as Tomcat's does
_sessions: set[str] = set()
_sessions_lock = threading.Lock()

_literal = re.compile(r"'[^']*'|\"[^\"]*\"|\b\d+(?:\.\d+)?\b")


def shape(sql: str) -> str:
    """The merged SQL text as Druid's ``merge-sql`` would keep it: literals become ``?``."""
    merged = _literal.sub("?", sql)
    return re.sub(r"\s+", " ", merged).strip()[:200]


class _SqlRow:
    __slots__ = ("sql", "count", "error_count", "total_millis", "max_millis", "slow_count", "last_time")

    def __init__(self, sql: str) -> None:
        self.sql = sql
        self.count = 0
        self.error_count = 0
        self.total_millis = 0.0
        self.max_millis = 0.0
        self.slow_count = 0
        self.last_time: int | None = None


class Stats:
    """The console's numbers, kept the way Druid's own collectors keep them: one lock, in memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sql: dict[str, _SqlRow] = {}
        self.pool_opened = 0
        self.pool_closed = 0
        self.pool_checked_out = 0
        self.passed = 0  # statements the wall filter let through, seen by the driver
        self.wall_refusals = 0
        self.last_refused: str | None = None
        self.last_refused_time: int | None = None
        self.started_at = int(time.time() * 1000)

    def record_sql(self, sql: str, millis: float, error: bool) -> None:
        key = shape(sql)
        now = int(time.time() * 1000)
        with self._lock:
            row = self._sql.get(key)
            if row is None:
                row = self._sql[key] = _SqlRow(key)
            row.count += 1
            row.total_millis += millis
            row.max_millis = max(row.max_millis, millis)
            row.last_time = now
            if error:
                row.error_count += 1
            if millis >= SLOW_SQL_MILLIS:
                row.slow_count += 1

    def record_passed(self) -> None:
        with self._lock:
            self.passed += 1

    def record_refusal(self, sql: str) -> None:
        with self._lock:
            self.wall_refusals += 1
            self.last_refused = shape(sql)
            self.last_refused_time = int(time.time() * 1000)

    def attach_pool(self, engine: Any) -> None:
        """The pool's checkout/checkin counters as SQLAlchemy events, once per engine."""
        from sqlalchemy import event

        if getattr(engine, "_druid_stats_attached", False):
            return
        engine._druid_stats_attached = True

        def on_checkout(*_: Any) -> None:
            with self._lock:
                self.pool_checked_out += 1

        def on_checkin(*_: Any) -> None:
            with self._lock:
                self.pool_checked_out -= 1

        def on_connect(*_: Any) -> None:
            with self._lock:
                self.pool_opened += 1

        def on_close(*_: Any) -> None:
            with self._lock:
                self.pool_closed += 1

        event.listen(engine, "checkout", on_checkout)
        event.listen(engine, "checkin", on_checkin)
        event.listen(engine, "connect", on_connect)
        event.listen(engine, "close", on_close)

    def datasource(self, settings: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            checked_out, opened, closed = self.pool_checked_out, self.pool_opened, self.pool_closed
            execute_count = sum(row.count for row in self._sql.values())
            error_count = sum(row.error_count for row in self._sql.values())
            slow_count = sum(row.slow_count for row in self._sql.values())
        pooling = max(opened - closed - checked_out, 0)
        return {
            "content": {
                "ResultCode": 200,
                "DataSourceList": [
                    {
                        "name": "master",
                        "url": f"jdbc:mysql://{settings['host']}:{settings['port']}/{settings['database']}",
                        "username": settings["user"],
                        "dbType": "mysql",
                        "driverClassName": "com.mysql.cj.jdbc.Driver",
                        "activeCount": checked_out,
                        "poolingCount": pooling,
                        "poolOpenCount": opened,
                        "poolCloseCount": closed,
                        "executeCount": execute_count,
                        "errorCount": error_count,
                        "slowCount": slow_count,
                        "startTime": self.started_at,
                    }
                ],
            }
        }

    def sql_rows(self) -> dict[str, Any]:
        with self._lock:
            rows = [
                {
                    "sql": row.sql,
                    "count": row.count,
                    "errorCount": row.error_count,
                    "totalMillis": round(row.total_millis, 1),
                    "maxMillis": round(row.max_millis, 1),
                    "slowCount": row.slow_count,
                    "lastTime": row.last_time,
                }
                for row in sorted(self._sql.values(), key=lambda r: -r.total_millis)
            ]
        return {"content": {"ResultCode": 200, "rows": rows}}

    def wall(self) -> dict[str, Any]:
        with self._lock:
            refusals, passed = self.wall_refusals, self.passed
            last_text, last_time = self.last_refused, self.last_refused_time
        return {
            "content": {
                "ResultCode": 200,
                "checkCount": passed + refusals,
                "refusedCount": refusals,
                "lastRefusedText": last_text,
                "lastRefusedTime": last_time,
            }
        }


STATS = Stats()


def login(user: str | None, password: str | None) -> str | None:
    """One login attempt: the same credentials as application.yml's stat-view-servlet."""
    if secrets.compare_digest(user or "", LOGIN_USER) and secrets.compare_digest(password or "", LOGIN_PASSWORD):
        token = secrets.token_urlsafe(24)
        with _sessions_lock:
            _sessions.add(token)
        return token
    return None


def _authorized(headers: dict[str, str]) -> bool:
    for cookie in headers.get("cookie", "").split(";"):
        name, _, value = cookie.partition("=")
        if name.strip() == COOKIE:
            with _sessions_lock:
                return value.strip() in _sessions
    return False


def _logout(headers: dict[str, str]) -> None:
    for cookie in headers.get("cookie", "").split(";"):
        name, _, value = cookie.partition("=")
        if name.strip() == COOKIE:
            with _sessions_lock:
                _sessions.discard(value.strip())


def _page(title: str, body: str) -> bytes:
    html = f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body {{ font-family: "Helvetica Neue", Arial, "PingFang SC", "Microsoft YaHei", sans-serif;
        margin: 0; background: #f2f5f8; color: #2c3e50; }}
  header {{ background: #1f2d3d; color: #fff; padding: 14px 24px; display: flex;
          align-items: baseline; gap: 16px; }}
  header h1 {{ font-size: 18px; margin: 0; }}
  header a {{ color: #9db3c8; font-size: 13px; }}
  main {{ margin: 24px auto; max-width: 1100px; padding: 0 16px; }}
  .card {{ background: #fff; border: 1px solid #dde3ea; border-radius: 4px; margin-bottom: 20px; }}
  .card h2 {{ font-size: 15px; margin: 0; padding: 10px 16px; border-bottom: 1px solid #dde3ea; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  th, td {{ border-bottom: 1px solid #e8edf2; padding: 7px 12px; text-align: left; white-space: nowrap; }}
  th {{ background: #f7f9fb; color: #5a6a7a; }}
  td.sql, th.sql {{ white-space: normal; word-break: break-all; }}
  form {{ max-width: 360px; margin: 80px auto; background: #fff; border: 1px solid #dde3ea;
        border-radius: 4px; padding: 28px 32px; }}
  label {{ display: block; font-size: 13px; color: #5a6a7a; margin: 12px 0 4px; }}
  input {{ width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #ccd5dd;
         border-radius: 3px; font-size: 14px; }}
  button {{ margin-top: 18px; width: 100%; padding: 9px; background: #1f6feb; color: #fff;
          border: 0; border-radius: 3px; font-size: 14px; cursor: pointer; }}
  .warn {{ color: #c0392b; font-size: 13px; }}
  .bad {{ color: #c0392b; }}
  .note {{ color: #7f8c9b; font-size: 12px; margin-top: 10px; }}
</style>
</head>
<body>
{body}
</body>
</html>"""
    return html.encode("utf-8")


def _nav(target: str) -> bytes:
    """A same-page navigation that survives the dev proxy: the browser resolves the
    relative URL against the document it sees (``/dev-api/druid/…``), so a 302 whose
    ``Location`` the server writes from its own path would escape the proxy prefix."""
    return (
        f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="0;url={target}">
<script>location.replace("{target}")</script></head><body></body></html>"""
    ).encode("utf-8")


def _login_page(error: bool = False) -> bytes:
    warn = '<p class="warn">用户名或密码错误</p>' if error else ""
    return _page(
        "Druid Monitor - 登录",
        f"""<form method="post" action="login">
  <h1 style="font-size:16px;margin:0">Druid Monitor</h1>
  {warn}
  <label>用户名</label><input name="loginUsername" autofocus>
  <label>密码</label><input name="loginPassword" type="password">
  <button>登录</button>
  <p class="note">FastBee 数据库监控（Druid 等价页面）</p>
</form>""",
    )


def _console_page() -> bytes:
    return _page(
        "Druid Monitor",
        """<header>
  <h1>Druid Monitor（FastBee 等价页面）</h1>
  <a href="logout.html">退出登录</a>
</header>
<main>
  <div class="card"><h2>数据源</h2><div id="datasource">加载中…</div></div>
  <div class="card"><h2>SQL 监控</h2><div id="sql">加载中…</div></div>
  <div class="card"><h2>防火墙</h2><div id="wall">加载中…</div></div>
  <p class="note">本页是 Druid stat-view-servlet 的等价实现：SQL 按合并文本聚合（merge-sql），
     慢 SQL 阈值 1000ms；Web应用 / URI监控 / Spring监控 为 servlet 专有，无对应标签页。</p>
</main>
<script>
function esc(s){const d=document.createElement("div");d.textContent=s==null?"":String(s);return d.innerHTML}
function table(headers,rows,classes){
  let h="<table><tr>"+headers.map((x,i)=>`<th${classes&&classes[i]?' class="'+classes[i]+'"':""}>${x}</th>`).join("")+"</tr>";
  for(const r of rows)h+="<tr>"+r.map((c,i)=>`<td${classes&&classes[i]?' class="'+classes[i]+'"':""}>${c}</td>`).join("")+"</tr>";
  return h+"</table>";
}
async function load(){
  const ds=await (await fetch("datasource.json")).json();
  const s=ds.content.DataSourceList[0];
  document.getElementById("datasource").innerHTML=table(
    ["数据源","URL","用户名","活跃连接","池中连接","执行数","错误数","慢SQL"],
    [[esc(s.name),esc(s.url),esc(s.username),s.activeCount,s.poolingCount,s.executeCount,s.errorCount,s.slowCount]]);
  const q=await (await fetch("sql.json")).json();
  const rows=(q.content.rows||[]).slice(0,50).map(r=>[esc(r.sql),r.count,r.errorCount,r.totalMillis,r.maxMillis,r.slowCount,
    r.lastTime?new Date(r.lastTime).toLocaleString():"-"]);
  document.getElementById("sql").innerHTML=rows.length
    ?table(["SQL","执行数","错误数","总耗时(ms)","最大耗时(ms)","慢SQL","最后执行"],rows,["sql"])
    :"<p style='padding:10px 16px'>暂无执行记录</p>";
  const w=await (await fetch("wall.json")).json().catch(()=>null);
  const c=w&&w.content;
  document.getElementById("wall").innerHTML=c?table(["检查次数","拒绝次数","最近拒绝的SQL","拒绝时间"],
    [[c.checkCount,c.refusedCount,esc(c.lastRefusedText||"-"),c.lastRefusedTime?new Date(c.lastRefusedTime).toLocaleString():"-"]],["sql"])
    :"<p class='bad'>加载失败</p>";
}
load().catch(e=>document.body.insertAdjacentHTML("beforeend",`<p class="warn" style="text-align:center">${e}</p>`));
</script>""",
    )


def _json(status: int, payload: Any, extra_headers: list[tuple[str, str]] | None = None) -> tuple[int, list[tuple[str, str]], bytes]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, [("content-type", "application/json;charset=utf-8"), *(extra_headers or [])], body


async def handle(scope: Any, receive: Any, send: Any) -> bool:
    """Answer ``/druid/*`` with the equivalent console. False: the path is not ours."""
    path = scope.get("path", "")
    if not path.startswith("/druid"):
        return False
    method = scope.get("method", "GET").upper()
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    authed = _authorized(headers)

    async def respond(status: int, headers_: list[tuple[str, str]], body: bytes) -> None:
        wire = [(name.encode("latin-1"), value.encode("latin-1")) for name, value in headers_]
        await send({"type": "http.response.start", "status": status, "headers": wire})
        await send({"type": "http.response.body", "body": body})

    if path in ("/druid", "/druid/", "/druid/index.html"):
        await respond(200, [("content-type", "text/html;charset=utf-8")], _nav("login.html"))
        return True

    if path == "/druid/login.html":
        await respond(200, [("content-type", "text/html;charset=utf-8")], _console_page() if authed else _login_page())
        return True

    if path == "/druid/login" and method == "POST":
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        form = parse_qs(body.decode("utf-8", "replace"))
        token = login(form.get("loginUsername", [""])[0], form.get("loginPassword", [""])[0])
        if token is None:
            await respond(200, [("content-type", "text/html;charset=utf-8")], _login_page(error=True))
            return True
        cookie = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax"
        await respond(200, [("content-type", "text/html;charset=utf-8"), ("set-cookie", cookie)], _nav("login.html"))
        return True

    if path == "/druid/logout.html":
        _logout(headers)
        clearing = f"{COOKIE}=; Path=/; HttpOnly; Max-Age=0"
        await respond(200, [("content-type", "text/html;charset=utf-8"), ("set-cookie", clearing)], _nav("login.html"))
        return True

    if path.endswith(".json"):
        if not authed:
            await respond(*_json(401, {"msg": "未登录", "code": 401}))
            return True
        from fastbee.db.engine import SETTINGS

        if path == "/druid/datasource.json":
            await respond(*_json(200, STATS.datasource(SETTINGS)))
            return True
        if path == "/druid/sql.json":
            await respond(*_json(200, STATS.sql_rows()))
            return True
        if path == "/druid/wall.json":
            await respond(*_json(200, STATS.wall()))
            return True

    await respond(404, [("content-type", "text/html;charset=utf-8")], b"<html><body><h1>404</h1></body></html>")
    return True
