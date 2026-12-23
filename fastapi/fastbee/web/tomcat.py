"""The responses Tomcat sends itself, before the application sees the request.

Measured on the Java oracle with raw request lines (tests/test_firewall.py):

- A request line Tomcat will not parse (an invalid target, an invalid method token) gets its
  error page: 400 with text/html, a Content-Language of en and no message.
- TRACE is refused at the adapter with 405 and an Allow header naming the default servlet's
  methods; CONNECT gets 501.
- A method Spring Security's StrictHttpFirewall does not know (anything but the eight HTTP
  methods, case-sensitive) gets the 500 page: the firewall refuses the request again while
  Tomcat is forwarding to Boot's /error page, so Boot's JSON never gets written.
"""

from __future__ import annotations

REASONS = {
    400: "Bad Request",
    405: "Method Not Allowed",
    500: "Internal Server Error",
    501: "Not Implemented",
}

DEFAULT_SERVLET_ALLOW = "HEAD, DELETE, POST, GET, OPTIONS, PUT"

HTTP_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE")

_STYLE = (
    '<style type="text/css">body {font-family:Tahoma,Arial,sans-serif;} h1, h2, h3, b {color:white;'
    "background-color:#525D76;} h1 {font-size:22px;} h2 {font-size:16px;} h3 {font-size:14px;} "
    "p {font-size:12px;} a {color:black;} .line {height:1px;background-color:#525D76;border:none;}"
    "</style>"
)


def page(status: int) -> str:
    """Tomcat's ErrorReportValve page for the status, as Boot configures it (no message, no server info)."""
    title = f"HTTP Status {status} \u2013 {REASONS[status]}"
    return f'<!doctype html><html lang="en"><head><title>{title}</title>{_STYLE}</head><body><h1>{title}</h1></body></html>'


class Refused(Exception):
    """Tomcat, or Spring Security's firewall, answered the request itself."""

    def __init__(self, status: int, body: str, headers: tuple[tuple[str, str], ...] = ()):
        super().__init__(status)
        self.status = status
        self.body = body
        self.headers = headers


# ---- sendRedirect: the Location header Tomcat writes (org.apache.catalina.connector.Response)

_URL_SAFE = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.!*'()/")


def redirect_location(request, location: str | None) -> str | None:
    """Response.toAbsolute: a location with a scheme stays as it is; one that starts with two slashes
    only gets the request's scheme; one that starts with a slash is the request's server and that
    path; any other is resolved against the directory of the request's URI.  Raises JavaError where
    Tomcat raises IllegalArgumentException (a path that climbs above the root), which sendRedirect
    turns into a 404."""
    from fastbee.web.errors import JavaError

    if location is None:
        return None
    leading_slash = location.startswith("/")
    if location.startswith("//"):
        return request.getScheme() + ":" + location
    if not leading_slash and _has_scheme(location):
        return location
    scheme, name, port = request.getScheme(), request.getServerName(), request.getServerPort()
    url = f"{scheme}://{name}"
    if (scheme == "http" and port != 80) or (scheme == "https" and port != 443):
        url += f":{port}"
    if not leading_slash:
        path = request.getDecodedRequestURI() or ""
        url += _encode_url(path, 0, path.rfind("/")) + "/"
    url += location
    try:
        return _normalize_redirect(url)
    except ValueError as error:
        raise JavaError(None, "java.lang.IllegalArgumentException") from error


def _has_scheme(location: str) -> bool:
    """UriUtil.hasScheme: a colon after nothing but letters, digits, +, - and dots."""
    for index, char in enumerate(location):
        if char == ":":
            return index > 0
        if not (char.isascii() and (char.isalnum() or char in "+-.")):
            return False
    return False


def _encode_url(text: str, start: int, end: int) -> str:
    """UEncoder.encodeURL over the safe set WITH_SLASH: what is not in it is written %XX, as UTF-8."""
    out = []
    for char in text[start:end]:
        if char in _URL_SAFE:
            out.append(char)
        else:
            out.extend(f"%{byte:02X}" for byte in char.encode("utf-8"))
    return "".join(out)


def _normalize_redirect(url: str) -> str:
    """Response.normalize on the Location: the query or fragment is cut off and put back; a path that
    ends in / or /.. gets a closing slash; then /./ and /../ are folded wherever they are, and a
    /../ right after the authority is refused (it would climb above the root)."""
    index = url.find("?")
    if index == -1:
        index = url.find("#")
    query = ""
    if index > -1:
        url, query = url[:index], url[index:]
    if url.endswith("/.") or url.endswith("/.."):
        url += "/"
    search = 0
    for _ in range(3):  # the third slash: where the path after the authority begins
        search = url.find("/", search + 1)
    while (found := url.find("/./")) >= 0:
        url = url[:found] + url[found + 2 :]
    while (found := url.find("/../")) >= 0:
        if found == search:
            raise ValueError("above the root")
        previous = url.rfind("/", 0, found)
        url = url[:previous] + url[found + 3 :]
    return url + query
