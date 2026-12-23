"""The request line passes Tomcat's parser and Spring Security's firewall before anything else.

The expectations were read off the Java oracle with raw request lines.  The second test sends the
same lines to the oracle again, when it is running (tools/oracle.sh start), and compares.
"""

import json
import socket

import httpx
import pytest

from fastbee.web import firewall
from fastbee.web.firewall import FirewallRejected
from fastbee.web.tomcat import Refused, page

TOMCAT = [
    "/system/user/li%2Fst",
    "/system/user/li%2fst",
    "/system/user/a%5Cb",
    "/system/user/a\\b",
    "/system/user/[b]",
    "/system/user/a|b",
    "/system/user/a^b",
    '/system/user/a"b',
    "/system/user/a<b",
    "/system/user/a>b",
    "/system/user/a{b}",
    "/system/user/a}b",
    "/system/user/a`b",
    "/system/user/li%st",
    "/system/user/li%2",
    "/system/user/li%00st",
    "/system/user/a%00b",
    "/system/user/..%2f",
    "/system/user/.%/61",
    "/../x",
    "/a/../..",
    "/..",
    "/../../etc/passwd",
    "/../system/user/list",
    "/system/user/list#",
    "/system/user/list#x",
    "/system/user/li st",
]
FIREWALL = [
    "/system/user/..;/list",
    "/system/user/list;x=1",
    "/getInfo;x=1",
    "/system/user/1;a=b",
    "/system/user/list/;",
    "/system/user/1;",
    "/system/user/1;jsessionid=1",
    "/;/",
    "/x;/y",
    "/system/user/a%3Bb",
    "/system/user/a%3bb",
    "/system//user/list",
    "/system/user//",
    "/system/user/list//",
    "/getInfo//",
    "/system/user//1",
    "/system/user/1//",
    "//system/user/list",
    "///system/user/list",
    "//",
    "//x",
    "//x/",
    "//x//",
    "//localhost:8091/system/user/list",
    "//system/user//list",
    "/system/user/%2e%2e/user/list",
    "/system/user/%2e/user/list",
    "/system/user/%2elist",
    "/%2e",
    "/%2E",
    "/system/user/%2E",
    "/system/user/x%2ey",
    "/system/user/%2e/list",
    "/system/user/li%25st",
    "/system/user/a%252fb",
    "/system/user/%2E%2E",
    "/system/user/%2e%2e/x",
    "/system/user/1%0A",
    "/system/user/a%0Ab",
    "/system/user/a%0Db",
    "/system/user/a%0ab",
    "/system/user/..",
    "/system/user/.",
    "/system/user/./",
    "/system/user/./.",
    "/system/user/./list",
    "/system/user/../user/list",
    "/./system/user/list",
    "/system/./user/list",
    "/system/./user/../user/list",
    "/.",
    "/system/user/list/.",
    "/system/user/list/..",
    "/system/user/x/..",
    "/system/user/x/.",
    "/system/user/x/./",
    "/system/user/x/../",
    "/system/user/..;",
    "/system/user/.;",
    "/system/user/;.",
]
PASSING = [
    "/",
    "/system/user/list",
    "/system/user/list/",
    "/SYSTEM/user/list",
    "/system/user/.../list",
    "/system/user/li%73t",
    "/system/user/%6Cist",
    "/system/user/%20",
    "/system/user/1%20",
    "/system/user/%201",
    "/system/user/+",
    "/system/user/+5",
    "/system/user/0x1f",
    "/system/user/%235",
    "/system/user/li+st",
    "/system/user/a%7Fb",
    "/system/user/a%1f",
    "/system/user/a%3Fb",
    "/system/user/a%23b",
    "/system/user/a%5Eb",
    "/system/user/a%7Cb",
    "/system/user/a%5Bb",
    "/system/user/a%5Db",
    "/system/user/a%09b",
    "/system/user/%C3",
    "/system/user/%FF",
    "/system/user/%C0%AE",
    "/system/user/%E0%80%AF",
    "/system/u%73er/list",
    "/system/user/a'b",
    "/system/user/a@b",
    "/system/user/a!b",
    "/system/user/a$b",
    "/system/user/a&b",
    "/system/user/a(b)",
    "/system/user/a*b",
    "/system/user/a,b",
    "/system/user/a;b" if False else "/system/user/a=b",
    "/system/user/a~b",
    "/system/user/%22b",
    "/system/user/%3Cb",
    "/system/user/%3Eb",
    "/system/user/%7Bb%7D",
    "/system/user/%60b",
    "/system/user/%E4%B8%AD",
    "/system/user/list%3Fx=1",
]
BAD_METHODS = [
    "GE(T",
    "G@T",
    "G?T",
    "G=T",
    "G,T",
    "G;T",
    "G:T",
    "G[T",
    "G]T",
    "G{T",
    "G}T",
    "G\\T",
    'G"T',
    "G\x7fT",
    "G\xc3\xa9T",
    "G\x01T",
    "G\tT",
]
UNKNOWN_METHODS = [
    "",
    "FOO",
    "get",
    "Trace",
    "trace",
    "PROPFIND",
    "LINK",
    "G!T",
    "G'T",
    "G|T",
    "G^T",
    "G`T",
    "G%41T",
]
ORACLE = ("localhost", 8091)


@pytest.mark.parametrize("path", TOMCAT)
def test_tomcat_refuses_the_target(path):
    with pytest.raises(Refused) as raised:
        firewall.screen(b"GET", path.encode("latin-1"))
    assert (raised.value.status, raised.value.body, raised.value.headers) == (400, page(400), ())
    assert page(400).startswith(
        '<!doctype html><html lang="en"><head><title>HTTP Status 400 \u2013 Bad Request</title>'
    )


@pytest.mark.parametrize("method", BAD_METHODS)
def test_tomcat_refuses_the_method_token(method):
    with pytest.raises(Refused) as raised:
        firewall.screen(method.encode("latin-1"), b"/x")
    assert raised.value.status == 400


def test_tomcat_refuses_trace_and_connect():
    with pytest.raises(Refused) as raised:
        firewall.screen(b"TRACE", b"/system/user//x")
    assert (raised.value.status, raised.value.headers, raised.value.body) == (
        405,
        (("Allow", "HEAD, DELETE, POST, GET, OPTIONS, PUT"),),
        page(405),
    )
    with pytest.raises(Refused) as raised:
        firewall.screen(b"CONNECT", b"/x")
    assert (raised.value.status, raised.value.headers) == (501, ())
    assert "Not Implemented" in raised.value.body


@pytest.mark.parametrize("method", UNKNOWN_METHODS)
def test_firewall_refuses_an_unknown_method(method):
    """The firewall refuses it again on the way to Boot's error page, so Tomcat's 500 page is what is left."""
    with pytest.raises(Refused) as raised:
        firewall.screen(method.encode("latin-1"), b"/system/user//x")
    assert (raised.value.status, raised.value.headers) == (500, ())


def test_a_bad_target_outranks_a_bad_method():
    with pytest.raises(Refused) as raised:
        firewall.screen(b"FOO", b"/system/user/a%b")
    assert raised.value.status == 400
    with pytest.raises(Refused) as raised:
        firewall.screen(b"TRACE", b"/system/user/a%b")
    assert raised.value.status == 400


@pytest.mark.parametrize("path", FIREWALL)
def test_firewall_refuses(path):
    with pytest.raises(FirewallRejected) as raised:
        firewall.screen(b"GET", path.encode())
    assert raised.value.request_uri == path


@pytest.mark.parametrize("path", PASSING)
def test_passes_through_unchanged(path):
    url = firewall.screen(b"GET", path.encode())
    assert url.request_uri == path


def test_decoding_for_lookup():
    assert firewall.screen(b"GET", b"/system/user/%4Cist?x=%2F").lookup == "/system/user/List"
    assert firewall.screen(b"GET", b"/system/user/%6Cist").lookup == "/system/user/list"
    assert firewall.screen(b"GET", b"/system/user/%C0%AE").lookup == "/system/user/\ufffd\ufffd"
    assert firewall.screen(b"GET", b"/system/user/%E4%B8%AD").lookup == "/system/user/中"
    assert (
        firewall.screen(b"GET", b"/system/user/a+b").lookup == "/system/user/a+b"
    )  # + is not a space in a path
    assert firewall.screen(b"GET", b"/system/user/list%3Fx=1").lookup == "/system/user/list?x=1"


@pytest.fixture(scope="module")
def oracle_token():
    try:
        client = httpx.Client(base_url=f"http://{ORACLE[0]}:{ORACLE[1]}", trust_env=False, timeout=5)
        client.get("/")
    except httpx.HTTPError:
        pytest.skip("the Java oracle is not running")
    import redis

    cache = redis.Redis(host="localhost", port=6380, db=0, socket_connect_timeout=2)
    captcha = client.get("/captchaImage").json()
    answer = json.loads(cache.get(f"captcha_codes:{captcha['uuid']}"))
    token = client.post(
        "/login",
        json={"username": "admin", "password": "Admin@12345", "code": answer, "uuid": captcha["uuid"]},
    ).json()["token"]
    client.close()
    return "Bearer " + token


def raw_request(method: str, path: str, authorization: str) -> tuple[int, dict, bytes]:
    stream = socket.create_connection(ORACLE, timeout=10)
    stream.sendall(
        f"{method} {path} HTTP/1.1\r\nHost: {ORACLE[0]}:{ORACLE[1]}\r\nAuthorization: {authorization}\r\nConnection: close\r\n\r\n".encode(
            "latin-1"
        )
    )
    data = b""
    while chunk := stream.recv(65536):
        data += chunk
    stream.close()
    head, _, chunked = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    headers = dict(line.split(": ", 1) for line in lines[1:] if ": " in line)
    body = b""
    if headers.get("Transfer-Encoding", "").lower() == "chunked":  # de-chunk what came over the wire
        rest = chunked
        while True:
            size_line, _, rest = rest.partition(b"\r\n")
            size = int(size_line.split(b";")[0], 16)
            if size == 0:
                break
            body += rest[:size]
            rest = rest[size + 2 :]
    else:
        body = chunked
    return int(lines[0].split()[1]), {k.lower(): v for k, v in headers.items()}, body


def test_classification_matches_the_live_server(oracle_token):
    checked = 0
    for path in TOMCAT + FIREWALL + PASSING:
        status, headers, body = raw_request("GET", path, oracle_token)
        try:
            url = firewall.screen(b"GET", path.encode())
        except Refused as refused:
            assert (
                status,
                headers.get("content-type", "").startswith("text/html"),
                headers.get("content-language"),
            ) == (refused.status, True, "en"), path
            assert body.decode() == refused.body, path
            assert headers.get("allow") == (refused.headers[0][1] if refused.headers else None), path
        except FirewallRejected as rejected:
            assert status == 500 and headers.get("content-type") == "application/json", path
            assert json.loads(body) == {
                "timestamp": json.loads(body)["timestamp"],
                "status": 500,
                "error": "Internal Server Error",
                "path": rejected.request_uri,
            }, path
        else:
            assert (
                status not in (400, 500) or status == 500 and json.loads(body).get("path") != url.request_uri
            ), path
        checked += 1
    assert checked == len(TOMCAT + FIREWALL + PASSING)


@pytest.mark.parametrize("method", BAD_METHODS + UNKNOWN_METHODS + ["TRACE", "OPTIONS"])
def test_methods_match_the_live_server(method, oracle_token):
    for path in ("/x", "/system/user//x", "/system/user/a%b"):
        status, headers, body = raw_request(method, path, oracle_token)
        try:
            firewall.screen(method.encode("latin-1"), path.encode())
        except Refused as refused:
            assert (status, headers.get("content-type", "").startswith("text/html"), body.decode()) == (
                refused.status,
                True,
                refused.body,
            ), (method, path)
            assert headers.get("allow") == (refused.headers[0][1] if refused.headers else None), (
                method,
                path,
            )
        except FirewallRejected:
            assert status == 500 and headers.get("content-type") == "application/json", (method, path)
        else:
            assert status == 404, (method, path)
