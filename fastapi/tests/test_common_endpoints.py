"""The common slice through the pipeline: the generic downloads and uploads, the redirecting
Swagger page, the in-memory swagger sample users, the registration form and the device clock.
The answers are the ones the Java oracle gave for the same requests; the harness compares the
same routes against the oracle as a whole."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from fastbee.server import multipart, wire
from fastbee.settings import Settings
from fastbee.web.dispatch import Application
from tests.test_dispatch import StubSessions, call

TOKEN = [("Authorization", "Bearer stub-token")]
UPLOAD_URL = re.compile(r"http://localhost:8091/profile/upload/\d{4}/\d\d/\d\d/[^\"]+")
MILLIS = re.compile(r"\d{13}")


def upload(
    app: Application, path: str, *fields: tuple[str, str | tuple[str, bytes, str]]
) -> tuple[int, dict, bytes]:
    """A multipart request through the pipeline, its form parsed the way the ASGI layer parses it."""
    body, kind = multipart_body(*fields)
    raw_path, _, query = path.encode("latin-1").partition(b"?")
    scope = {
        "type": "http",
        "method": "POST",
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
            (b"authorization", b"Bearer stub-token"),
            (b"content-type", kind.encode()),
        ],
    }
    form = asyncio.run(multipart(scope, body))
    status, wire, payload = app.handle(scope, body, form)
    merged: dict[str, str] = {}
    for name, value in wire:
        merged[name.lower()] = value
    return status, merged, payload


@pytest.fixture(scope="module")
def app() -> Application:
    wired = wire(Settings())
    return Application(wired.settings, StubSessions(), port=8091, signatures=wired.signatures)


def multipart_body(*fields: tuple[str, str | tuple[str, bytes, str]]) -> tuple[bytes, str]:
    """A multipart/form-data body: a plain field is (name, value), a file is (name, (filename, bytes, type))."""
    boundary = "fastbeeboundary7f3a9c"
    parts = []
    for name, value in fields:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'.encode())
        if isinstance(value, tuple):
            filename, data, kind = value
            parts.append(f'; filename="{filename}"\r\nContent-Type: {kind}\r\n\r\n'.encode() + data + b"\r\n")
        else:
            parts.append(f"\r\n\r\n{value}\r\n".encode())
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def test_the_swagger_page_redirects_to_swagger_ui_with_the_default_locale(app):
    status, headers, body = call(app, "GET", "/tool/swagger", TOKEN)
    assert (status, body) == (302, b"")
    assert headers["location"] == "http://localhost:8091/swagger-ui.html"
    assert headers["content-language"] == "zh-CN"
    assert "content-type" not in headers


def test_a_lang_parameter_puts_that_locale_on_the_redirect(app):
    _, headers, _ = call(app, "GET", "/tool/swagger?lang=en_US", TOKEN)
    assert (headers["location"], headers["content-language"]) == (
        "http://localhost:8091/swagger-ui.html",
        "en-US",
    )


def test_the_location_names_the_host_the_request_came_to(app):
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/tool/swagger",
        "raw_path": b"/tool/swagger",
        "query_string": b"",
        "headers": [(b"host", b"example.org:8080"), (b"authorization", b"Bearer stub-token")],
    }
    _, wire, _ = app.handle(scope, b"")
    assert [value for name, value in wire if name == "Location"] == [
        "http://example.org:8080/swagger-ui.html"
    ]


def test_the_swagger_page_needs_a_session(app):
    status, headers, body = call(app, "GET", "/tool/swagger")
    assert status == 200 and json.loads(body)["code"] == 401


def test_the_sample_users_start_with_two_and_the_path_variable_must_be_a_number(app):
    status, headers, body = call(app, "GET", "/test/user/list", TOKEN)
    assert status == 200 and headers["content-type"] == "application/json"
    assert json.loads(body) == {
        "code": 200,
        "msg": "操作成功",
        "data": [
            {"userId": 1, "username": "admin", "password": "admin123", "mobile": "15888888888"},
            {"userId": 2, "username": "ry", "password": "admin123", "mobile": "15666666666"},
        ],
    }
    assert json.loads(call(app, "GET", "/test/user/9", TOKEN)[2]) == {
        "code": 500,
        "msg": "用户不存在",
        "data": None,
    }
    assert json.loads(call(app, "GET", "/test/user/abc", TOKEN)[2]) == {
        "msg": "请求参数类型不匹配，参数[userId]要求类型为：'java.lang.Integer'，但输入值为：'abc'",
        "code": 500,
    }


def test_save_update_and_delete_change_the_map_and_come_back_round(app):
    assert json.loads(call(app, "POST", "/test/user/save", TOKEN)[2]) == {
        "code": 500,
        "msg": "用户ID不能为空",
        "data": None,
    }
    form = b"userId=5&username=five&password=p"
    form_headers = [*TOKEN, ("Content-Type", "application/x-www-form-urlencoded")]
    assert json.loads(call(app, "POST", "/test/user/save", form_headers, form)[2]) == {
        "code": 200,
        "msg": "操作成功",
        "data": None,
    }
    assert [user["userId"] for user in json.loads(call(app, "GET", "/test/user/list", TOKEN)[2])["data"]] == [
        1,
        2,
        5,
    ]
    body = json.dumps({"userId": 5, "username": "six", "mobile": "123"}).encode()
    answer = call(app, "PUT", "/test/user/update", [*TOKEN, ("Content-Type", "application/json")], body)[2]
    assert json.loads(answer) == {"code": 200, "msg": "操作成功", "data": None}
    assert json.loads(call(app, "GET", "/test/user/5", TOKEN)[2])["data"] == {
        "userId": 5,
        "username": "six",
        "password": None,
        "mobile": "123",
    }
    assert json.loads(call(app, "DELETE", "/test/user/5", TOKEN)[2]) == {
        "code": 200,
        "msg": "操作成功",
        "data": None,
    }
    assert json.loads(call(app, "DELETE", "/test/user/5", TOKEN)[2]) == {
        "code": 500,
        "msg": "用户不存在",
        "data": None,
    }
    assert len(json.loads(call(app, "GET", "/test/user/list", TOKEN)[2])["data"]) == 2


def test_the_anonymous_probe_answers_nothing(app):
    status, headers, body = call(app, "GET", "/test2/add")
    assert (status, body) == (200, b"") and "content-type" not in headers


def test_the_clock_echoes_the_device_time_and_gives_its_own_twice(app):
    answer = json.loads(call(app, "GET", "/iot/tool/ntp?deviceSendTime=1700000000000", TOKEN)[2])
    assert list(answer) == ["deviceSendTime", "serverRecvTime", "serverSendTime"]
    assert answer["deviceSendTime"] == 1700000000000 and answer["serverRecvTime"] <= answer["serverSendTime"]


def test_a_missing_file_downloads_as_its_name_over_an_empty_body(app):
    status, headers, body = call(app, "GET", "/common/download?fileName=x.txt", TOKEN)
    assert (status, body) == (200, b"")
    name = MILLIS.sub("<millis>", headers["download-filename"])
    assert name == "<millis>x.txt"
    assert MILLIS.sub("<millis>", headers["content-disposition"]) == (
        "attachment; filename=<millis>x.txt;filename*=utf-8''<millis>x.txt"
    )
    assert headers["access-control-expose-headers"] == "Content-Disposition,download-filename"
    assert headers["content-type"] == "application/octet-stream"


def test_a_refused_download_name_writes_nothing(app):
    for path in (
        "/common/download",
        "/common/download?fileName=../etc/passwd.txt",
        "/common/download?fileName=x.exe",
    ):
        status, headers, body = call(app, "GET", path, TOKEN)
        assert (status, body) == (200, b""), path
        assert "content-type" not in headers and "content-disposition" not in headers, path


def test_a_resource_download_names_the_last_path_segment(app):
    status, headers, body = call(
        app, "GET", "/common/download/resource?resource=/profile/upload/x.png", TOKEN
    )
    assert (status, body) == (200, b"")
    assert headers["download-filename"] == "x.png" and headers["content-type"] == "application/octet-stream"
    assert headers["content-disposition"] == "attachment; filename=x.png;filename*=utf-8''x.png"
    status, headers, body = call(
        app, "GET", "/common/download/resource?resource=/profile/upload/x.php", TOKEN
    )
    assert (status, body, headers.get("content-type")) == (200, b"", None)


def test_one_upload_is_stored_under_the_day_and_answered_by_its_url(app):
    status, headers, payload = upload(app, "/common/upload", ("file", ("note.txt", b"hello", "text/plain")))
    answer = json.loads(payload)
    assert (status, headers["content-type"], list(answer)) == (
        200,
        "application/json",
        ["msg", "fileName", "code", "newFileName", "url", "originalFilename"],
    )
    assert answer["originalFilename"] == "note.txt" and answer["msg"] == "操作成功"
    assert UPLOAD_URL.fullmatch(answer["url"]) and answer["url"].endswith(answer["newFileName"])


def test_without_a_file_the_upload_answers_an_exception_without_a_message(app):
    for body, kind in (
        (b"", ""),
        (b"file=abc", "application/x-www-form-urlencoded"),
        (b"", "multipart/form-data; boundary=x"),
    ):
        headers = TOKEN + ([("Content-Type", kind)] if kind else [])
        status, _, payload = call(app, "POST", "/common/upload", headers, body)
        assert (status, json.loads(payload)) == (200, {"msg": None, "code": 500}), (body, kind)


def test_several_uploads_are_answered_as_joined_lists(app):
    _, _, payload = upload(
        app,
        "/common/uploads",
        ("files", ("a.txt", b"a", "text/plain")),
        ("files", ("b.txt", b"b", "text/plain")),
    )
    answer = json.loads(payload)
    assert list(answer) == ["msg", "urls", "code", "newFileNames", "fileNames", "originalFilenames"]
    assert answer["originalFilenames"] == "a.txt,b.txt" and len(answer["urls"].split(",")) == 2
    assert json.loads(call(app, "POST", "/common/uploads", TOKEN)[2]) == {"msg": None, "code": 500}


def test_registration_needs_the_captcha_first(app):
    status, headers, payload = call(app, "POST", "/register", [("Content-Type", "application/json")], b"{}")
    assert status == 200 and json.loads(payload) == {"msg": "The verification code has expired", "code": 500}
    assert headers["content-type"] == "application/json;charset=UTF-8"
