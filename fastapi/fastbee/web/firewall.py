"""What Tomcat and Spring Security do with a request line before any application code runs.

Measured on the Java oracle with raw request lines (tests/test_firewall.py, and against the live
server in its last test):

- Tomcat answers 400 with its own error page for a target it will not parse: a space, a control
  character, a byte above 0x7f or one of " < > \\ [ ] ^ ` { | } #; a % that is not followed by two
  hex digits or that encodes NUL, a slash or a backslash; or a ".." that climbs above the root.
  Once the target is parsed Tomcat refuses TRACE (405) and CONNECT (501) the same way.
- Spring Security's StrictHttpFirewall then refuses, with a 500 and Spring Boot's "whitelabel"
  JSON, whatever contains a semicolon (also encoded), two slashes, a "." or ".." segment, an
  encoded period, an encoded percent, an encoded line feed or carriage return.  A method it does
  not know gets Tomcat's 500 page instead (see tomcat.py).
- Anything else is left alone: the request URI is the target path exactly as it came, and
  Spring MVC matches handlers on its percent-decoded form (UTF-8, a bad byte becomes U+FFFD).
"""

from __future__ import annotations

from dataclasses import dataclass

from fastbee.web.tomcat import DEFAULT_SERVLET_ALLOW, HTTP_METHODS, Refused, page

_TOMCAT_FORBIDDEN = set(b' "<>\\[]^`{|}#')
_TOMCAT_ENCODED = {b"00", b"2f", b"5c"}
_HEX = set(b"0123456789abcdefABCDEF")
_TOKEN_SPECIAL = set(b'()<>@,;:\\"/[]?={}{} \t')


class FirewallRejected(Exception):
    """StrictHttpFirewall refused the request; Spring Boot's error page answers 500."""

    def __init__(self, request_uri: str):
        super().__init__(request_uri)
        self.request_uri = request_uri


@dataclass(frozen=True)
class Url:
    request_uri: str  # request.getRequestURI(): the target path as it came, without the query
    lookup: str  # the decoded path Spring MVC matches handler patterns against


def screen(method: bytes, target: bytes) -> Url:
    """The request line (method and target) as the servlet container and the firewall leave it."""
    _tomcat_method(method)
    path = target.partition(b"?")[0]
    _tomcat_path(path)
    if method == b"TRACE":
        raise Refused(405, page(405), (("Allow", DEFAULT_SERVLET_ALLOW),))
    if method == b"CONNECT":
        raise Refused(501, page(501))
    if method.decode("ascii") not in HTTP_METHODS:
        raise Refused(500, page(500))
    request_uri = path.decode("ascii")
    _firewall(request_uri)
    return Url(request_uri, _decode(path))


def _tomcat_method(method: bytes) -> None:
    if any(byte < 0x21 or byte >= 0x7F or byte in _TOKEN_SPECIAL for byte in method):
        raise Refused(400, page(400))


def _tomcat_path(path: bytes) -> None:
    index, depth = 0, 0
    for byte in path:
        if byte < 0x21 or byte >= 0x7F or byte in _TOMCAT_FORBIDDEN:
            raise Refused(400, page(400))
    while index < len(path):
        byte = path[index]
        if byte == 0x25:  # %
            escape = path[index + 1 : index + 3].lower()
            if len(escape) != 2 or any(digit not in _HEX for digit in escape) or escape in _TOMCAT_ENCODED:
                raise Refused(400, page(400))
            index += 3
        else:
            index += 1
    for segment in path.split(b"/")[1:]:
        if segment == b"..":
            depth -= 1
            if depth < 0:
                raise Refused(400, page(400))
        elif segment:
            depth += 1


def _firewall(request_uri: str) -> None:
    lower = request_uri.lower()
    if any(mark in request_uri for mark in (";", "//")) or any(
        mark in lower for mark in ("%3b", "%2e", "%25", "%0a", "%0d")
    ):
        raise FirewallRejected(request_uri)
    if any(segment in (".", "..") for segment in request_uri.split("/")):
        raise FirewallRejected(request_uri)


def _decode(path: bytes) -> str:
    out = bytearray()
    index = 0
    while index < len(path):
        byte = path[index]
        if byte == 0x25:
            out.append(int(path[index + 1 : index + 3], 16))
            index += 3
        else:
            out.append(byte)
            index += 1
    return out.decode("utf-8", "replace")
