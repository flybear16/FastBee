"""Tomcat's redirect Location against the connector's own class (tests/oracle/RedirectOracle.java
over tomcat-embed-core 9.0.102): the same request and location must give the same header."""

from __future__ import annotations

import base64

from fastbee.web import tomcat
from fastbee.web.errors import JavaError
from fastbee.web.servlet import HttpServletRequest
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

REQUESTS = [  # scheme, server name, port, request URI
    ("http", "localhost", 8091, "/tool/swagger"),
    ("http", "localhost", 80, "/a/b/c"),
    ("http", "example.org", 8080, "/x%20y/z"),
    ("http", "[::1]", 9000, "/p"),
    ("https", "example.org", 443, "/a/b/c"),
]
LOCATIONS = [
    "/swagger-ui.html",
    "/",
    "//elsewhere.example/page",
    "http://other.example/x",
    "https:x",
    "mailto:a@b",
    "a.b/c",
    "plain",
    "../up",
    "/a/./b",
    "/a/../b",
    "/a/b/../../c",
    "/a/b/../../../c",
    "/a//b",
    "/a?b=1&c=2",
    "/a#frag",
    "/a/./b?q/../r",
    "/../x",
    "/x/..",
    "/x/.",
    "/中文 path/q",
    "/a%20b/c",
    "",
    "x",
    ":",
    "1:2",
    "-a",
    "+",
    ".",
]


def request(scheme: str, name: str, port: int, uri: str) -> HttpServletRequest:
    headers = [("Host", f"{name}:{port}")]
    scope = {"scheme": scheme}
    return HttpServletRequest("GET", uri, uri, "", headers, b"", [], {}, ("127.0.0.1", 1), port, scope)


def decode(text: str) -> str | None:
    return None if text == "null" else base64.b64decode(text).decode()


def encode(value: str | None) -> str:
    return "-" if value is None else base64.b64encode(value.encode()).decode()


def test_redirect_location_agrees_with_tomcat():
    lines, cases = [], []
    for scheme, name, port, uri in REQUESTS:
        for location in LOCATIONS:
            lines.append("\t".join([encode(scheme), encode(name), str(port), encode(uri), encode(location)]))
            cases.append((request(scheme, name, port, uri), location))
    answers = jdk_oracle.run("RedirectOracle", "\n".join(lines) + "\n").splitlines()
    assert len(answers) == len(cases)
    wrong = []
    for (req, location), answer in zip(cases, answers, strict=True):
        try:
            ported: object = tomcat.redirect_location(req, location)
        except JavaError as error:
            ported = "!" + error.java_class
        expected: object = answer if answer.startswith("!") else decode(answer)
        if ported != expected:
            wrong.append((location, ported, expected))
    assert wrong == []
