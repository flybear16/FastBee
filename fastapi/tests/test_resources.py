"""The static files under /profile/**, which Spring MVC's ResourceHttpRequestHandler serves from the
profile directory: the media types against the jars' own classes (tests/oracle/MediaTypeOracle.java,
the tables themselves against MimeMappingsDump and the spring-web jar), and the handler's answers
to the requests a browser or a client sends, as the Java oracle gave them."""

from __future__ import annotations

import base64
import json
import os
import zipfile

import pytest

from fastbee.server import wire
from fastbee.settings import RESOURCES, Settings
from fastbee.web import resources
from fastbee.web.dispatch import Application
from tests import jdk_oracle
from tests.test_dispatch import StubSessions

pytestmark = jdk_oracle.requires_jdk

TOKEN = [("Authorization", "Bearer stub-token")]
DATA = b"0123456789abcdefghij"  # twenty bytes
MTIME_MS = 1700000000123
HTTP_DATE = "Tue, 14 Nov 2023 22:13:20 GMT"
FRAMEWORK = (
    "vary",
    "x-content-type-options",
    "x-xss-protection",
    "x-frame-options",
)  # the security chain's own headers


def encode(value: str | None) -> str:
    return "-" if value is None else base64.b64encode(value.encode()).decode()


def decode(text: str) -> str | None:
    return None if text == "null" else base64.b64decode(text).decode()


def tables() -> tuple[dict[str, str], dict[str, str]]:
    return resources._tables()


def names() -> list[str]:
    context, factory = tables()
    specials = [
        "X.JPG",
        "x.Js",
        "x.",
        "noext",
        "x.tar.gz",
        ".hidden",
        "x.m4a",
        "x.webm",
        "x.md",
        "x.csv",
        "x.xlsx",
        "dir.with.dot/x",
        "x.exe",
        "x.bin",
        "a.b.c.PnG",
        "x.ogg.ogg",
        "…png",
        "x.png ",
        " x.png",
        "x.pNg\x00",
    ]
    return sorted({f"x.{extension}" for extension in set(context) | set(factory)} | set(specials))


@pytest.fixture(scope="module")
def app() -> Application:
    wired = wire(Settings())
    return Application(wired.settings, StubSessions(), port=8091, signatures=wired.signatures)


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """A profile directory of its own for the test: one file of twenty bytes, its time fixed."""
    (tmp_path / "upload").mkdir()
    (tmp_path / "upload" / "notes.txt").write_bytes(DATA)
    (tmp_path / "upload" / "data.json").write_bytes(DATA)
    (tmp_path / "empty.txt").write_bytes(b"")
    for name in ("upload/notes.txt", "upload/data.json", "empty.txt"):
        os.utime(tmp_path / name, ns=(MTIME_MS * 10**6, MTIME_MS * 10**6))
    monkeypatch.setattr(resources, "_profile", lambda: tmp_path)
    return tmp_path


def wire_headers(app: Application, method: str, path: str, headers: list[tuple[str, str]] = TOKEN):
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
            *((name.lower().encode(), value.encode("latin-1")) for name, value in headers),
        ],
    }
    status, wire, payload = app.handle(scope, b"")
    return status, [(name.lower(), value) for name, value in wire if name.lower() not in FRAMEWORK], payload


def body_of(answer: tuple) -> bytes:
    return answer[2]


def ordered(wire: list[tuple[str, str]]) -> list[str]:
    return [name for name, _ in wire]


def test_media_types_agree_with_the_jars():
    values = names()
    answers = jdk_oracle.run(
        "MediaTypeOracle", "\n".join(encode(value) for value in values) + "\n"
    ).splitlines()
    assert len(answers) == len(values)
    wrong = [
        (value, resources.media_type_of(value), decode(answer))
        for value, answer in zip(values, answers, strict=True)
        if resources.media_type_of(value) != decode(answer)
    ]
    assert not wrong, wrong[:12]


def test_the_tables_came_from_the_jars():
    dumped = jdk_oracle.run("MimeMappingsDump")
    assert (RESOURCES / "mime" / "boot.properties").read_text("ascii") == dumped
    with zipfile.ZipFile(jdk_oracle.LIB / "spring-web-5.3.39.jar") as archive:
        assert (RESOURCES / "mime" / "spring.types").read_bytes() == archive.read(
            "org/springframework/http/mime.types"
        )


def test_a_file_goes_out_whole_with_its_own_headers(app, profile):
    status, headers, body = wire_headers(app, "GET", "/profile/upload/notes.txt")
    assert (status, body) == (200, DATA)
    assert ordered(headers) == [
        "last-modified",
        "accept-ranges",
        "content-type",
        "content-length",
    ]  # the type and the length last, at commit
    assert dict(headers) == {
        "last-modified": HTTP_DATE,
        "accept-ranges": "bytes",
        "content-type": "text/plain",
        "content-length": "20",
    }
    status, headers, body = wire_headers(app, "GET", "/profile/upload/data.json")
    assert (status, dict(headers)["content-type"], body) == (200, "application/json", DATA)


def test_the_media_types_a_client_meets(app, profile):
    assert resources.media_type_of("x.js") == "application/javascript"
    assert (
        resources.media_type_of("x.exe") == "application/x-msdownload"
    )  # octet-stream in Boot's table, completed by Spring's
    assert resources.media_type_of("noext") == "application/octet-stream"


def test_head_answers_the_headers_and_no_body(app, profile):
    status, headers, body = wire_headers(app, "HEAD", "/profile/upload/notes.txt")
    assert (status, body) == (200, b"")
    assert dict(headers) == {
        "last-modified": HTTP_DATE,
        "accept-ranges": "bytes",
        "content-type": "text/plain",
        "content-length": "20",
    }
    status, headers, body = wire_headers(
        app, "HEAD", "/profile/upload/notes.txt", TOKEN + [("Range", "bytes=0-4")]
    )
    assert (status, body) == (206, b"")
    assert dict(headers) == {
        "last-modified": HTTP_DATE,
        "accept-ranges": "bytes",
        "content-range": "bytes 0-4/20",
        "content-type": "text/plain",
        "content-length": "5",
    }
    status, headers, body = wire_headers(
        app, "HEAD", "/profile/upload/notes.txt", TOKEN + [("Range", "bytes=0-1,3-4")]
    )
    assert (status, body) == (206, b"")
    boundary = dict(headers)["content-type"].partition("boundary=")[2]
    assert (
        dict(headers)["content-type"] == f"multipart/byteranges; boundary={boundary}"
    )  # no length from the handler: the length of the body a GET would write
    assert dict(headers)["content-length"] == str(len(multipart_body(boundary, DATA, [(0, 1), (3, 4)])))


def test_options_is_answered_with_the_allowed_methods_and_other_methods_are_refused(app, profile):
    status, headers, body = wire_headers(app, "OPTIONS", "/profile/upload/notes.txt")
    assert (status, body) == (200, b"") and dict(headers)["allow"] == "GET,HEAD,OPTIONS"
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        status, headers, body = wire_headers(app, method, "/profile/upload/notes.txt")
        assert status == 405 and dict(headers)["allow"] == "GET, HEAD"
        assert json.loads(body)["status"] == 405 and json.loads(body)["path"] == "/profile/upload/notes.txt"


def test_what_is_not_a_file_under_the_profile_is_not_found(app, profile):
    for path in (  # a ".." segment never gets this far: the firewall refuses it with a 500 first
        "/profile/nope.txt",
        "/profile/upload",
        "/profile/upload/",
        "/profile",
        "/profile/",
        "/profile/WEB-INF/x",
        "/profile/META-INF/x",
        "/profile/upload/notes.txt/x",
    ):
        status, headers, body = wire_headers(app, "GET", path)
        assert status == 404, path
        assert json.loads(body)["path"] == path
    status, headers, body = wire_headers(app, "HEAD", "/profile/nope.txt")
    assert (status, body) == (404, b"")


def test_conditional_requests(app, profile):
    not_modified, _, body = wire_headers(
        app, "GET", "/profile/upload/notes.txt", TOKEN + [("If-Modified-Since", HTTP_DATE)]
    )
    assert (not_modified, body) == (304, b"")
    status, headers, body = wire_headers(
        app,
        "GET",
        "/profile/upload/notes.txt",
        TOKEN + [("If-Modified-Since", "Tue, 14 Nov 2023 22:13:19 GMT")],
    )
    assert (status, body) == (200, DATA)  # a second before the file's time, cut to whole seconds
    for value in ("garbage", "2024-01-01T00:00:00Z", "", "0"):
        status, _, body = wire_headers(
            app, "GET", "/profile/upload/notes.txt", TOKEN + [("If-Modified-Since", value)]
        )
        assert (status, body) == (200, DATA), value
    status, headers, body = wire_headers(
        app,
        "GET",
        "/profile/upload/notes.txt",
        TOKEN + [("If-Modified-Since", "Sun, 20 Dec 2026 15:39:06 GMT; length=35")],
    )
    assert status == 304  # a parameter list: Spring reads the part before the semicolon
    status, headers, body = wire_headers(
        app,
        "GET",
        "/profile/upload/notes.txt",
        TOKEN + [("If-Unmodified-Since", "Tue, 14 Nov 2023 22:13:19 GMT")],
    )
    assert (status, body, headers) == (
        412,
        b"",
        [("last-modified", HTTP_DATE)],
    )  # no type, and no body: the wire adds a length of 0
    status, headers, body = wire_headers(
        app,
        "GET",
        "/profile/upload/notes.txt",
        TOKEN + [("If-Unmodified-Since", HTTP_DATE), ("If-Modified-Since", HTTP_DATE)],
    )
    assert (status, body) == (200, DATA)  # satisfied: If-Modified-Since is not looked at
    assert (
        dict(
            wire_headers(app, "GET", "/profile/upload/notes.txt", TOKEN + [("If-None-Match", '"x"')])[1][:4]
        )["content-length"]
        == "20"
    )  # no ETag here


def test_byte_ranges(app, profile):
    for value, bounds in (
        ("bytes=0-4", (0, 4)),
        ("bytes=15-", (15, 19)),
        ("bytes=-5", (15, 19)),
        ("bytes=-999", (0, 19)),
        ("bytes=0-999", (0, 19)),
        ("bytes=0-0", (0, 0)),
        ("bytes= 0-1", (0, 1)),
        ("bytes=+5-+7", (5, 7)),
    ):
        status, headers, body = wire_headers(
            app, "GET", "/profile/upload/notes.txt", TOKEN + [("Range", value)]
        )
        assert (status, body) == (206, DATA[bounds[0] : bounds[1] + 1]), value
        assert ordered(headers) == [
            "last-modified",
            "accept-ranges",
            "content-range",
            "content-type",
            "content-length",
        ], value
        assert dict(headers)["content-range"] == f"bytes {bounds[0]}-{bounds[1]}/20" and dict(headers)[
            "content-length"
        ] == str(bounds[1] - bounds[0] + 1)
    for value in (
        "bytes=20-",
        "bytes=-0",
        "bytes=1-0",
        "items=0-4",
        "bytes=abc",
        "bytes=0- 1",
        "bytes=0 -1",
        "bytes=1_0-12",
        "bytes=-",
        "bytes=5--1",
        "bytes=99999999999999999999-",
        "bytes=5,+7",
        "bytes=" + ",".join(["0-1"] * 101),
    ):
        status, headers, body = wire_headers(
            app, "GET", "/profile/upload/notes.txt", TOKEN + [("Range", value)]
        )
        assert status == 416, value
        assert ordered(headers) == [
            "last-modified",
            "accept-ranges",
            "content-range",
            "content-type",
            "transfer-encoding",
        ], value  # the error page's type after the handler's headers, and its body goes out in chunks
        assert (
            dict(headers)["content-range"] == "bytes */20"
            and json.loads(body)["status"] == 416
            and json.loads(body)["error"] == "Requested range not satisfiable"
        )
    status, headers, body = wire_headers(app, "GET", "/profile/empty.txt", TOKEN + [("Range", "bytes=0-")])
    assert status == 416


def multipart_body(boundary: str, data: bytes, regions: list[tuple[int, int]]) -> bytes:
    parts = []
    for start, end in regions:
        parts += [
            f"\r\n--{boundary}\r\nContent-Type: text/plain\r\nContent-Range: bytes {start}-{end}/{len(data)}\r\n\r\n".encode(),
            data[start : end + 1],
        ]
    parts.append(f"\r\n--{boundary}--".encode())
    return b"".join(parts)


def test_several_ranges_go_out_as_one_multipart_body(app, profile):
    status, headers, body = wire_headers(
        app, "GET", "/profile/upload/notes.txt", TOKEN + [("Range", "bytes=0-1,,3-4,5-5,5-5")]
    )
    assert status == 206
    assert ordered(headers) == [
        "last-modified",
        "accept-ranges",
        "content-type",
        "transfer-encoding",
    ]  # streamed region by region: no length on a GET, the body in chunks
    boundary = dict(headers)["content-type"].partition("boundary=")[2]
    assert dict(headers)["content-type"] == f"multipart/byteranges; boundary={boundary}"
    assert 30 <= len(boundary) <= 40 and all(char in resources.BOUNDARY_CHARS for char in boundary)
    assert body == multipart_body(
        boundary, DATA, [(0, 1), (3, 4), (5, 5), (5, 5)]
    )  # in the order asked for, duplicates kept


def test_a_range_header_without_any_range_gives_an_empty_multipart_body(app, profile):
    status, headers, body = wire_headers(
        app, "GET", "/profile/upload/notes.txt", TOKEN + [("Range", "bytes=")]
    )
    assert status == 206  # the status was set before the ranges were read, and nothing refuses an empty list
    boundary = dict(headers)["content-type"].partition("boundary=")[2]
    assert ordered(headers) == ["last-modified", "accept-ranges", "content-type", "transfer-encoding"]
    assert body == f"\r\n--{boundary}--".encode()  # the closing line, and no part before it
    status, headers, body = wire_headers(
        app, "GET", "/profile/upload/notes.txt", TOKEN + [("Range", "bytes=,,,")]
    )
    assert (
        status == 206
        and body == f"\r\n--{dict(headers)['content-type'].partition('boundary=')[2]}--".encode()
    )
    status, headers, body = wire_headers(
        app, "GET", "/profile/upload/notes.txt", TOKEN + [("Range", "bytes= , ")]
    )
    assert status == 206  # the same: every part is trimmed away


def test_anonymous_requests_only_fetch(app, profile):
    status, headers, body = wire_headers(app, "GET", "/profile/upload/notes.txt", [])
    assert (status, body) == (200, DATA)
    for method in ("OPTIONS", "POST"):
        status, headers, body = wire_headers(app, method, "/profile/upload/notes.txt", [])
        assert status == 200 and json.loads(body)["code"] == 401, (
            method
        )  # HTTP 200 with AjaxResult's 401: every other route answers so too
    status, headers, body = wire_headers(app, "HEAD", "/profile/upload/notes.txt", [])
    assert (status, body) == (200, b"") and dict(headers)["content-length"] == str(
        len(body_of(wire_headers(app, "POST", "/profile/upload/notes.txt", [])))
    )
