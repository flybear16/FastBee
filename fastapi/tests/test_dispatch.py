"""The pipeline against the Java oracle: the anonymous baseline, routing verdicts, CORS, binding errors.

The anonymous layer was recorded from the oracle into docs/baseline/anonymous.json; the candidate
answers the same requests here through the pipeline.  Everything else is compared with the oracle
live, when it is running (tools/oracle.sh start).  The candidate then runs with a stub session
service, so that requests with a token reach Spring MVC without a login, and its handlers are
replaced by one that reports it ran, so that only the framework decides the responses.
"""

from __future__ import annotations

import json
import re
import socket
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from fastbee.server import Dispatcher, wire
from fastbee.settings import Settings
from fastbee.web import container, registry
from fastbee.web.dispatch import AjaxResult, Application, content_disposition

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "docs" / "baseline"
ORACLE = ("localhost", 8091)
SECURITY = {
    "x-content-type-options": "nosniff",
    "x-xss-protection": "1; mode=block",
    "x-frame-options": "SAMEORIGIN",
}
UNSTABLE = {"date", "server", "content-length", "connection", "keep-alive", "transfer-encoding"}


class _Login:
    needChangePwd = False
    expireTime = 4102444800000
    userId, userName, language = 1, "admin", "zh-CN"
    permissions = {"*:*:*"}
    roles = [SimpleNamespace(roleKey="admin")]
    user = SimpleNamespace(admin=True, userName="admin", roles=[])
    token, username = "stub-token", "admin"


class StubSessions:
    """TokenService for requests that carry a token: one admin session that never expires."""

    def __init__(self):
        self.user = _Login()

    def getLoginUser(self, request):
        return self.user if request.getHeader("Authorization") else None

    def setLoginUser(self, user):
        pass

    def delLoginUser(self, token):
        pass

    def verifyToken(self, user):
        pass


@pytest.fixture(scope="module")
def application() -> Application:
    wired = wire(Settings())
    return Application(wired.settings, StubSessions(), port=8091, signatures=wired.signatures)


def call(
    application: Application,
    method: str,
    path: str,
    headers: list[tuple[str, str]] | None = None,
    body: bytes = b"",
):
    """A raw request to the candidate: (status, headers with duplicates joined ", ", body)."""
    raw_path, _, query = path.encode("latin-1").partition(b"?")
    scope = {
        "type": "http",
        "method": method,
        "root_path": "",
        "scheme": "http",
        "server": ("localhost", 8091),
        "client": ("127.0.0.1", 50000),
        "path": path,
        "raw_path": raw_path,
        "query_string": query,
        "http_version": "1.1",
        "headers": [
            (b"host", b"localhost:8091"),
            *((name.lower().encode(), value.encode("latin-1")) for name, value in headers or []),
        ],
    }
    status, wire, payload = application.handle(scope, body)
    merged: dict[str, str] = {}
    for name, value in wire:
        merged[name.lower()] = f"{merged[name.lower()]}, {value}" if name.lower() in merged else value
    return status, merged, payload


def asgi(application: Application, method: str, path: str) -> httpx.Response:
    """The same request through the ASGI layer, the way uvicorn would hand it over."""

    async def run():
        transport = httpx.ASGITransport(app=Dispatcher(None, application))
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8091") as client:
            return await client.request(method, path)

    import asyncio

    return asyncio.run(run())


def login() -> str:
    """An admin token on the oracle: the captcha answer is read from the harness Redis."""
    import redis

    with httpx.Client(base_url=f"http://{ORACLE[0]}:{ORACLE[1]}", trust_env=False, timeout=20) as probe:
        cache = redis.Redis(host="localhost", port=6380, db=0, socket_connect_timeout=2)
        captcha = probe.get("/captchaImage").json()
        answer = json.loads(cache.get(f"captcha_codes:{captcha['uuid']}"))
        return (
            "Bearer "
            + probe.post(
                "/login",
                json={
                    "username": "admin",
                    "password": "Admin@12345",
                    "code": answer,
                    "uuid": captcha["uuid"],
                },
            ).json()["token"]
        )


class Oracle:
    """Raw requests to the oracle with an admin token; /logout ends the token, so it logs in again."""

    def __init__(self):
        self.token: str | None = None

    def raw(self, method: str, path: str, headers: list[tuple[str, str]], body: bytes = b""):
        if self.token is None:
            try:
                self.token = login()
            except (httpx.HTTPError, KeyError, TypeError):
                pytest.skip("the Java oracle is not running")
        result = raw(method, path, [("Authorization", self.token), *headers], body, ORACLE[1])
        if (
            result[2].startswith(b'{"msg":"\xe8\xaf\xb7\xe6\xb1\x82\xe8\xae\xbf\xe9\x97\xae')
            or path == "/logout"
            or method == "OPTIONS"
            and path == "/logout"
        ):
            self.token = None  # the session is gone (a logout ran): the next request logs in again
        return result


@pytest.fixture(scope="module")
def oracle_token():
    return Oracle()


def raw(method: str, path: str, headers: list[tuple[str, str]], body: bytes, port: int):
    """A raw request line over a socket, so no client normalizes the target first."""
    stream = socket.create_connection((ORACLE[0], port), timeout=10)
    extra = "".join(f"{name}: {value}\r\n" for name, value in headers)
    stream.sendall(
        f"{method} {path} HTTP/1.1\r\nHost: {ORACLE[0]}:{port}\r\n{extra}Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode(
            "latin-1"
        )
        + body
    )
    data = b""
    while chunk := stream.recv(65536):
        data += chunk
    stream.close()
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    wire: dict[str, str] = {}
    for line in lines[1:]:
        if ": " in line:
            name, _, value = line.partition(": ")
            key = name.lower()
            wire[key] = f"{wire[key]}, {value}" if key in wire else value
    if wire.get("transfer-encoding", "").lower() == "chunked":
        out = b""
        while True:
            size_line, _, rest = rest.partition(b"\r\n")
            size = int(size_line.split(b";")[0], 16)
            if size == 0:
                break
            out += rest[:size]
            rest = rest[size + 2 :]
        rest = out
    return int(lines[0].split()[1]), wire, rest


# ---------------------------------------------------------------- the recorded anonymous layer


def test_every_protected_route_answers_401_like_the_oracle(application):
    recorded = json.loads((BASELINE / "anonymous.json").read_text(encoding="utf-8"))
    wrong = []
    for key, expected in recorded.items():
        if expected["json"] is None or expected["json"].get("code") != 401:
            continue
        method, _, path = key.partition(" ")
        response = asgi(application, method, path)
        headers = {name: value for name, value in response.headers.items() if name not in UNSTABLE}
        if (response.status_code, headers, response.json()) != (
            expected["status"],
            expected["headers"],
            expected["json"],
        ):
            wrong.append(key)
    assert not wrong, f"{len(wrong)} protected routes differ: {wrong[:10]}"


def test_public_routes_keep_their_status_and_headers(application):
    recorded = json.loads((BASELINE / "anonymous.json").read_text(encoding="utf-8"))
    wrong = []
    for key, expected in recorded.items():
        if expected["json"] is not None and expected["json"].get("code") == 401:
            continue
        method, _, path = key.partition(" ")
        endpoint = application.router.resolve(method, path.split("?")[0])
        endpoint = getattr(endpoint, "endpoint", None)
        if endpoint is None or registry.handler(endpoint) is None:
            continue  # the body of a public route is its handler's; until it is ported a stub answers
        response = asgi(application, method, path)
        headers = {name: value for name, value in response.headers.items() if name not in UNSTABLE}
        framework = {
            name: value for name, value in expected["headers"].items() if name in SECURITY or name == "vary"
        }
        if response.status_code != expected["status"] or any(
            headers.get(name) != value for name, value in framework.items()
        ):
            wrong.append((key, response.status_code, expected["status"]))
    assert not wrong, wrong


def test_an_action_without_a_port_answers_with_the_stub(application):
    candidates = [
        e
        for e in registry.load()
        if registry.handler(e) is None
        and e.permit_all
        and not e.params
        and len(e.paths) == 1
        and "{" not in e.paths[0]
        and ("GET" in e.methods or not e.methods)
    ]
    if not candidates:
        pytest.skip("every public parameterless GET action is ported")
    endpoint = candidates[0]
    status, wire, payload = call(application, "GET", endpoint.paths[0])
    assert (status, wire.get("content-type"), json.loads(payload)) == (
        200,
        "application/json",
        {"msg": f"{endpoint.key}: not ported", "code": 500},
    )


def test_welcome_and_logout(application):
    response = asgi(application, "GET", "/")
    assert (response.status_code, response.headers["content-type"]) == (200, "text/plain;charset=UTF-8")
    assert (
        response.text
        == "Welcome to the fastbee backend management framework, the current version: v2.1.0, please access it through the front-end address."
    )
    assert {name: response.headers[name] for name in SECURITY} == SECURITY
    response = asgi(application, "POST", "/logout")
    assert (response.status_code, response.headers["content-type"], response.json()) == (
        200,
        "application/json;charset=utf-8",
        {"msg": "退出成功", "code": 200},
    )


# ---------------------------------------------------------------- routing verdicts, live

METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD")
PATHS = (
    "/",
    "/getInfo",
    "/getInfo/",
    "/system/user",
    "/system/user/",
    "/system/user/list",
    "/system/user/list/",
    "/system/user/1",
    "/system/user/1/",
    "/no/such/path",
    "/logout",
    "/logout/",
    "/test2/add",
    "/app/language/list",
    "/app/language/list/",
    "/iot/device",
    "/SYSTEM/user/list",
    "/system/user/list,/x",
    "/system/user/%4Cist",
)
RAW = [
    ("GET", "/system/user//1"),
    ("GET", "//system/user/list"),
    ("GET", "/system/user/.."),
    ("GET", "/system/user/list;x"),
    ("TRACE", "/system/user/list"),
    ("FOO", "/system/user/list"),
    ("OPTIONS", "/system/user//list"),
    ("GET", "/system/user/a%b"),
    ("GET", "http://localhost:8091/x"),
    ("GET", "http://other/x"),
    ("GET", "/system/user/list#f"),
    ("OPTIONS", "*"),
    ("GET", "*"),
]
ROUTES = [(m, p) for m in METHODS for p in PATHS] + RAW


def verdict(status: int, wire: dict[str, str], payload: bytes, method: str) -> tuple:
    """What the server decided, without what the handler produced."""
    try:
        body = json.loads(payload)
    except ValueError:
        body = payload.decode("utf-8", "replace")
    security = tuple(sorted(name for name in wire if name in SECURITY))
    if method == "HEAD":  # the body is not sent: the status alone tells a handler from an error page
        return (
            status,
            "handler" if status == 200 else wire.get("content-type", ""),
            wire.get("allow"),
            None,
            wire.get("accept-patch"),
            security,
        )
    if isinstance(body, dict) and "timestamp" in body:
        body = {
            key: value for key, value in body.items() if key != "timestamp"
        }  # Boot's error page, without its clock
    elif status == 200 and not (
        isinstance(body, dict) and str(body.get("msg", "")).startswith("Request method ")
    ):
        return (
            200,
            "handler",
            None,
            "handler",
            None,
            security,
        )  # a handler answered: what it wrote is not the framework's
    return status, wire.get("content-type", ""), wire.get("allow"), body, wire.get("accept-patch"), security


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_routing_verdicts_match_the_live_server(application, oracle_token, method, path):
    headers = [("Authorization", "Bearer stub")]
    ours = verdict(*call(application, method, path, headers), method)
    theirs = verdict(*oracle_token.raw(method, path, []), method)
    assert ours == theirs, f"oracle: {theirs}\ncandidate: {ours}"


CORS = [
    ([("Origin", "http://a.example")], "GET", "/system/user/list"),
    ([("Origin", "http://localhost:8091")], "GET", "/system/user/list"),
    ([("Origin", "null")], "GET", "/system/user/list"),
    (
        [("Origin", "http://a.example"), ("Access-Control-Request-Method", "GET")],
        "OPTIONS",
        "/system/user/list",
    ),
    (
        [("Origin", "http://a.example"), ("Access-Control-Request-Method", "PATCH")],
        "OPTIONS",
        "/system/user/list",
    ),
    (
        [
            ("Origin", "http://a.example"),
            ("Access-Control-Request-Method", "GET"),
            ("Access-Control-Request-Headers", "content-type, x-token"),
        ],
        "OPTIONS",
        "/system/user/list",
    ),
    (
        [("Origin", "http://localhost:8091"), ("Access-Control-Request-Method", "GET")],
        "OPTIONS",
        "/system/user/list",
    ),
    (
        [("Origin", "http://a.example"), ("Access-Control-Request-Method", "GET")],
        "OPTIONS",
        "/system/user//list",
    ),
    (
        [("Origin", "http://a.example"), ("Access-Control-Request-Method", "GET")],
        "OPTIONS",
        "/system/user/list;x",
    ),
    ([("Origin", "http://a.example")], "OPTIONS", "/system/user/list"),
    ([("Origin", "http://a.example")], "GET", "/system/user//list"),
    ([("Origin", "http://[")], "GET", "/system/user/list"),
    ([("Origin", "http://a.example")], "GET", "/no/such/path"),
]


@pytest.mark.parametrize(("headers", "method", "path"), CORS)
def test_cors_headers_match_the_live_server(application, oracle_token, headers, method, path):
    def view(result):
        status, wire, _ = result
        keep = {
            name: sorted(value.split(",")) if name == "allow" else value
            for name, value in wire.items()
            if name.startswith("access-control") or name in ("allow", "accept-patch", "content-type", "vary")
        }
        # the allow header's order is the JVM's set iteration (identity hashes), not a contract
        return status, keep, tuple(sorted(name for name in wire if name in SECURITY))

    ours = view(call(application, method, path, [("Authorization", "Bearer stub"), *headers]))
    theirs = view(oracle_token.raw(method, path, headers))
    assert ours == theirs, f"oracle: {theirs}\ncandidate: {ours}"


# ---------------------------------------------------------------- binding errors, live

BINDING = [
    "GET /sip/mediaserver/check",
    "GET /sip/mediaserver/check?ip",
    "GET /sip/mediaserver/check?ip=&port=1&secret=",
    "GET /sip/mediaserver/check?port=x&ip=1",
    "GET /sip/mediaserver/check?ip=+&port=+&secret=x",
    "GET /sip/mediaserver/check?ip=%ZZ&port=1&secret=x",
    "GET /sip/mediaserver/check?port=%C2%A01&ip=a&secret=x",
    "GET /sip/mediaserver/check?port=9223372036854775808&ip=a&secret=x",
    "GET /sip/mediaserver/check?port=%3Cb%3E&ip=a&secret=x",
    "GET /sip/mediaserver/check?port=1,2&ip=a&secret=x",
    "GET /iot/tool/ntp",
    "GET /iot/tool/ntp?deviceSendTime=abc",
    "GET /iot/tool/ntp?deviceSendTime=%20",
    "GET /system/user/abc",
    "GET /system/user/+",
    "GET /system/user/%C2%A0",
    "GET /system/user/%E4%B8",
    "GET /system/user/9223372036854775808",
    "GET /system/user/%3Cscript%3E",
    "GET /system/user/a%27b",
    "GET /system/user/a%26b",
    "GET /system/user/%3Cb%3E",
    "GET /system/user/1,2",
    "GET /system/user/list?pageNum=abc&pageSize=xyz",
    "GET /system/user/list?pageNum=%C2%A0",
    "GET /system/user/list?pageNum=%E4%B8&pageSize=abc",
    "GET /system/user/list?pageNum=%FF&pageSize=abc",
    "GET /system/user/list?pageNum=%00&pageSize=abc",
    "GET /system/user/list?pageSize=abc&pageNum=%ZZ",
    "GET /system/user/list?pageNum=a=b",
    "GET /system/user/list?pageNum=1;2",
    "GET /system/user/list?pageNum=x&pageSize=abc",
    "GET /system/user/list?pageNum=%C2%A0&pageSize=%C2%A0",
    "GET /system/user/list?pageSize=abc&pageNum=abc",
    "GET /system/user/list?deptId=abc&status=1&pageSize=abc",
    "GET /system/user/list?deptId=%3Cb%3E&pageNum=abc",
    "GET /system/user/list?roleIds=abc",
    "GET /system/user/list?dept=abc",
    "GET /system/user/list?params=x",
    "GET /system/user/list?dept.deptId=abc",
    "GET /system/user/list?params%5BbeginTime%5D=x&pageNum=abc",
    "GET /system/user/list?roles%5B0%5D.roleId=abc",
    "GET /system/user/list?createTime=abc",
    "GET /system/user/list?roleIds=1,2",
    "GET /system/user/list?deptId=1&deptId=abc",
    "GET /system/user/list?deptId=1&deptId=2",
    "GET /system/user/list?roleIds=1&roleIds=x",
    "GET /system/user/list?roleIds=1,2&roleIds=3",
    # the properties of a bean are visited by name (WebUtils.getParametersStartingWith builds a TreeMap)
    "GET /system/user/list?pageNum=abc&deptId=abc",
    "GET /system/user/list?deptId=abc&pageNum=abc",
    "GET /system/user/list?pageSize=abc&deptId=abc",
    "GET /system/user/list?deptId=abc&pageSize=abc",
    "GET /system/user/list?pageSize=abc&roleId=abc",
    "GET /system/user/list?pageNum=abc&roleId=abc",
    "GET /system/user/list?pageSize=abc&userId=abc",
    "GET /system/user/list?deptId=abc&userId=abc&pageSize=abc&pageNum=abc",
    "GET /system/user/list?pageSize=abc&pageNum=abc&userName=x&status=1&deptId=abc",
    "GET /system/user/list?phonenumber=abc&deptId=abc",
    # an array parameter: one value splits at commas, several convert element by element
    "PUT /system/user/authRole?roleIds=1,x",
    "PUT /system/user/authRole?roleIds=1&roleIds=x",
    "PUT /system/user/authRole?roleIds=1,x&roleIds=3",
    "PUT /system/user/authRole?roleIds=&roleIds=x",
    "DELETE /iot/device/1,x",
    "DELETE /iot/device/%3Cb%3E",
    "DELETE /iot/clientDetails/1,x",
    "GET /iot/device/runningStatus?deviceId=5&deviceId=x",
    "GET /iot/device/runningStatus?deviceId=x&deviceId=5",
    "GET /iot/device/runningStatus?deviceId=x&deviceId=y",
    "GET /iot/device/runningStatus?deviceId=5,6",
    "GET /iot/device/runningStatus?deviceId=%20&deviceId=x",
    "POST /system/user",
    "POST /system/user|application/json|{",
    "POST /system/user|application/json|x",
    "POST /system/user|application/json|  ",
    "POST /system/user|application/json|null",
    'POST /system/user|application/json|{"userId":"abc"}',
    'POST /system/user|application/json|{"roleIds":"1"}',
    'POST /system/user|application/json|{"loginDate":"abc"}',
    'POST /system/user|application/json|{"dept":5}',
    "POST /system/user|application/json|[1]",
    "POST /system/user|text/plain|x",
    "POST /system/user||x",
    "POST /system/user|application/*+json|{",
    "POST /system/user|application/json; charset=|{",
    "POST /system/user|application/json;|{",
]


def split(item: str):
    method, _, rest = item.partition(" ")
    path, _, rest = rest.partition("|")
    content_type, _, body = rest.partition("|")
    return method, path, content_type, body.encode("latin-1")


IDENTITY_HASH = re.compile(r"\[Ljava\.lang\.String;@[0-9a-f]+")
HANDLER_RAN = {  # the oracle's handler bound the values, then failed inside
    "GET /iot/device/runningStatus?deviceId=5&deviceId=x",
    "DELETE /iot/clientDetails/1,x",
    "GET /sip/mediaserver/check?ip=&port=1&secret=",
}


@pytest.mark.parametrize("item", BINDING)
def test_binding_errors_match_the_live_server(application, oracle_token, monkeypatch, item):
    monkeypatch.setattr(
        registry, "handler", lambda endpoint: lambda *args, **kwargs: AjaxResult.success("handler ran")
    )
    method, path, content_type, body = split(item)
    headers = [
        ("Authorization", "Bearer stub"),
        *((("Content-Type", content_type),) if content_type or body else ()),
    ]
    status, wire, payload = call(application, method, path, headers, body)
    try:
        ours = json.loads(payload)
    except ValueError:
        ours = None
    content = (("Content-Type", content_type),) if content_type or body else ()
    oracle_status, oracle_wire, oracle_body = oracle_token.raw(method, path, list(content), body)
    theirs = json.loads(oracle_body)
    if item in HANDLER_RAN or theirs.get("code") == 200:  # the values bound, so the oracle's real handler ran
        assert ours == {"msg": "handler ran", "code": 200}
        return
    if isinstance(ours, dict) and isinstance(
        theirs, dict
    ):  # the oracle prints an identity hash the next run repeats
        ours = {
            key: IDENTITY_HASH.sub("[Ljava.lang.String;@", value) if isinstance(value, str) else value
            for key, value in ours.items()
        }
        theirs = {
            key: IDENTITY_HASH.sub("[Ljava.lang.String;@", value) if isinstance(value, str) else value
            for key, value in theirs.items()
        }
    # the error's content type is the oracle's: a converter writes it, and which one depends on the request
    assert (status, wire.get("content-type"), ours) == (
        oracle_status,
        oracle_wire.get("content-type"),
        theirs,
    ), f"oracle: {theirs}\ncandidate: {ours}"


# AbstractMessageConverterMethodProcessor.addContentDispositionHeader: a URI ending in an
# extension Spring does not trust a browser with gets "inline;filename=f.txt" on its JSON body


@pytest.mark.parametrize(
    ("uri", "pattern", "expected"),
    [
        (
            "/monitor/cache/clearCacheKey/sys_config:sys.index.skinName",
            "/monitor/cache/clearCacheKey/{cacheKey}",
            "inline;filename=f.txt",
        ),
        ("/system/user/list", "/system/user/list", None),
        ("/system/user/list.json", "/system/user/list", None),
        ("/system/user/list.JSON", "/system/user/list", None),
        ("/system/user/list.jpg", "/system/user/list", None),
        ("/system/user/1.svg", "/system/user/{userId}", "inline;filename=f.txt"),
        (
            "/system/user/1.html",
            "/system/user/{userId}",
            "inline;filename=f.txt",
        ),  # no handler here produces text/html
        ("/docs/index.html", "/docs/index.html", None),  # the pattern itself ends with it
        ("/system/user/list;jsessionid=abc", "/system/user/list", None),
        ("/system/user/list;a=b.json", "/system/user/list", None),
        ("/system/user/list;a=b.skin", "/system/user/list", "inline;filename=f.txt"),
        ("/system/user/.hidden", "/system/user/{name}", "inline;filename=f.txt"),
        ("/system/user%2Elist.skin", "/system/user/{name}", "inline;filename=f.txt"),
        ("/system/user/bob%2Ejson", "/system/user/{name}", None),
        ("/a.b/c", "/a.b/{x}", None),  # the dot is in a directory: no extension
        ("/", "/", None),
        ("/system/user/list.", "/system/user/list", None),  # the extension is empty: nothing to read
    ],
)
def test_content_disposition_names_a_text_file_for_an_unsafe_extension(uri, pattern, expected):
    assert content_disposition(uri, pattern) == expected


def test_the_error_page_carries_the_same_header():
    page = object.__new__(Application)._whitelabel(404, "/no/such/page.skin")
    assert page[0] == 404
    assert page[1][0] == ("Content-Disposition", "inline;filename=f.txt") and page[1][1][0] == "Content-Type"
    assert [name for name, _ in page[1]] == ["Content-Disposition", "Content-Type", "Transfer-Encoding"]
    plain = object.__new__(Application)._whitelabel(404, "/no/such/page.json")
    assert [name for name, _ in plain[1]] == [
        "Content-Type",
        "Transfer-Encoding",
    ]  # Boot writes the page through a view: no length, the body in chunks


# ---------------------------------------------------------------- response.reset(), live


def test_a_reset_response_keeps_only_what_was_written_after_it(application, oracle_token, monkeypatch):
    """The generator's zip download (GET /tool/gen/download) calls response.reset() and then sets
    its own headers.  Tomcat's reset clears what the filters wrote before the servlet, the Vary
    and CORS headers; Spring Security's X- headers are written when the response is committed,
    so they stay.  The oracle imports a table to have a zip to send; the candidate's action is
    replaced by one that writes the same headers, as no table is imported on its database."""

    def delete_everything() -> None:
        listing = oracle_token.raw(
            "GET", "/tool/gen/list?pageNum=1&pageSize=100", []
        )  # skips without the oracle
        ids = [str(row["tableId"]) for row in json.loads(listing[2])["rows"]]
        if ids:
            oracle_token.raw("DELETE", "/tool/gen/" + ",".join(ids), [])

    delete_everything()
    oracle_token.raw("POST", "/tool/gen/importTable?dataName=master&tables=iot_category", [])
    endpoint = application.router.resolve("GET", "/tool/gen/download/iot_category").endpoint

    class GenController:
        def download(self, response, tableName):
            response.reset()
            response.addHeader("Access-Control-Allow-Origin", "*")
            response.addHeader("Access-Control-Expose-Headers", "Content-Disposition")
            response.setHeader("Content-Disposition", 'attachment; filename="fastbee.zip"')
            response.setHeader("Content-Length", "2")
            response.setContentType("application/octet-stream; charset=UTF-8")
            response.getOutputStream().write(b"PK")

    bean = container.bean
    monkeypatch.setattr(
        container, "bean", lambda name: GenController() if name == endpoint.controller else bean(name)
    )

    def view(result):
        status, wire, body = result
        keep = {
            name: value
            for name, value in wire.items()
            if name.startswith("access-control-")
            or name in (*SECURITY, "vary", "content-disposition", "content-type")
        }
        return status, keep, body[:2] == b"PK"

    try:
        for headers in ([], [("Origin", "http://a.example")]):
            ours = view(
                call(
                    application,
                    "GET",
                    "/tool/gen/download/iot_category",
                    [("Authorization", "Bearer stub"), *headers],
                )
            )
            theirs = view(oracle_token.raw("GET", "/tool/gen/download/iot_category", headers))
            assert ours == theirs, f"oracle: {theirs}\ncandidate: {ours}"
        assert "vary" not in ours[1] and ours[1]["access-control-allow-origin"] == "*"
    finally:
        delete_everything()


# ---------------------------------------------------------------- the rate limiter aspect


def candidate_token() -> str:
    """An admin token on the running candidate, read the same way the oracle's is."""
    import redis

    with httpx.Client(base_url="http://localhost:8090", trust_env=False, timeout=20) as probe:
        cache = redis.Redis(host="localhost", port=6380, db=1, socket_connect_timeout=2)
        captcha = probe.get("/captchaImage").json()
        answer = json.loads(cache.get(f"captcha_codes:{captcha['uuid']}"))
        return (
            "Bearer "
            + probe.post(
                "/login",
                json={
                    "username": "admin",
                    "password": "Admin@12345",
                    "code": answer,
                    "uuid": captcha["uuid"],
                },
            ).json()["token"]
        )


def test_rate_limiter_leaves_the_same_key_and_value(oracle_token):
    """@RateLimiter(count = 120, LimitType.USER) of PlayerController#play: the aspect counts one
    request under rate_limit:{userId}-{class}-{method} before the handler denies the channel."""
    import redis

    try:
        candidate = httpx.Client(base_url="http://localhost:8090", trust_env=False, timeout=30)
        candidate.get("/captchaImage")
    except httpx.HTTPError:
        pytest.skip("the candidate is not running")
    stores = (
        redis.Redis(host="localhost", port=6380, db=0),
        redis.Redis(host="localhost", port=6380, db=1),
    )
    try:
        for store in stores:  # a fresh count on both sides
            for key in store.keys("rate_limit:*"):
                store.delete(key)
        theirs = oracle_token.raw("GET", "/sip/player/play/1/1", [])
        token = candidate_token()
        ours = candidate.get("/sip/player/play/1/1", headers={"Authorization": token})
        assert theirs[0] == ours.status_code, f"oracle: {theirs[0]}\ncandidate: {ours.status_code}"
        assert json.loads(theirs[2])["code"] == json.loads(ours.text)["code"]
        keys = []
        for store in stores:
            names = sorted(key.decode() for key in store.keys("rate_limit:*"))
            keys.append(names)
        assert keys[0] == keys[1], f"oracle keys: {keys[0]}\ncandidate keys: {keys[1]}"
        for name in keys[0]:
            oracle_value = stores[0].get(name)
            candidate_value = stores[1].get(name)
            assert oracle_value == candidate_value, f"{name}: {oracle_value} != {candidate_value}"
    finally:
        candidate.close()


# ---------------------------------------------------------------- a String to an enum, live


@pytest.mark.parametrize(
    ("direct", "runs"),
    [("LEFT", True), ("%20left%20", True), ("BAD", False)],
)
def test_a_path_variable_binds_to_an_enum_like_the_live_server(application, oracle_token, direct, runs):
    """A @PathVariable of an enum type goes through StringToEnumConverterFactory: the trimmed name
    of a constant runs the handler, any other text is a type mismatch with the enum's class name."""
    ours = call(application, "POST", f"/sip/ptz/ptz/1/1/{direct}/4", [("Authorization", "Bearer stub")])
    theirs = oracle_token.raw("POST", f"/sip/ptz/ptz/1/1/{direct}/4", [])
    if not runs:
        assert "类型为：'com.fastbee.sip.enums.Direct'" in json.loads(ours[2])["msg"]
    assert (ours[0], json.loads(ours[2])) == (theirs[0], json.loads(theirs[2])), f"oracle: {theirs[2]!r}"
