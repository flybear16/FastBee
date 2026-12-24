"""The servlet API as the ported handlers use it, and Tomcat's request parameter parsing.

- ``parameters``: Tomcat's request parameters.  Measured on the Java oracle (tests/test_servlet.py):
  a pair is split at its first ``=``, ``+`` is a space, a pair with an incomplete or non-hexadecimal
  ``%`` escape is dropped and nothing else is, and bytes that are not valid UTF-8 become U+FFFD.
- ``HttpServletRequest`` and ``HttpServletResponse``: the methods the controllers call on the
  injected request and response.  The dispatcher sends the response's status, headers and output.
- ``MultipartFile``: one uploaded part.
"""

from __future__ import annotations

import email.utils
import io
import re
from collections.abc import Iterator
from typing import Any

from fastbee.web.convert import parseInt
from fastbee.web.errors import JavaError
from fastbee.web.i18n import system_locale

_HEX = frozenset(b"0123456789abcdefABCDEF")


def url_decode(raw: bytes, charset: str = "utf-8") -> str | None:
    """Tomcat's URLDecoder: ``+`` is a space; None when an escape is incomplete or not hexadecimal."""
    out = bytearray()
    index = 0
    while index < len(raw):
        byte = raw[index]
        if byte == 0x2B:
            out.append(0x20)
        elif byte == 0x25:  # %
            if index + 2 >= len(raw) or raw[index + 1] not in _HEX or raw[index + 2] not in _HEX:
                return None
            out.append(int(raw[index + 1 : index + 3], 16))
            index += 2
        else:
            out.append(byte)
        index += 1
    return out.decode(charset, "replace")


def parameters(raw: bytes, charset: str = "utf-8") -> list[tuple[str, str]]:
    """The name/value pairs of a query string or an urlencoded body, in order, as Tomcat reads them."""
    out: list[tuple[str, str]] = []
    for pair in raw.split(b"&"):
        name, equals, value = pair.partition(b"=")
        if not name and not value:
            continue
        if b"%" in pair or b"+" in pair:
            decoded_name = url_decode(name, charset)
            decoded_value = url_decode(value, charset)
            if decoded_name is None or decoded_value is None:
                continue
        else:
            decoded_name = name.decode(charset, "replace")
            decoded_value = value.decode(charset, "replace")
        out.append((decoded_name, decoded_value if equals else ""))
    return out


class MultipartFile:
    """org.springframework.web.multipart.MultipartFile over one parsed part."""

    def __init__(self, name: str, filename: str | None, content_type: str | None, data: bytes):
        self.name = name
        self.filename = filename or ""
        self.contentType = content_type
        self.data = data

    def getName(self) -> str:
        return self.name

    def getOriginalFilename(self) -> str:
        return self.filename

    def getContentType(self) -> str | None:
        return self.contentType

    def isEmpty(self) -> bool:
        return not self.data

    def getSize(self) -> int:
        return len(self.data)

    def getBytes(self) -> bytes:
        return self.data

    def getInputStream(self) -> io.BytesIO:
        return io.BytesIO(self.data)

    def transferTo(self, dest: Any) -> None:
        """Write the part to a file, given as a path or as anything ``os.fspath`` accepts."""
        import os

        path = os.fspath(getattr(dest, "path", dest))
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(self.data)


class HttpSession:
    """A session that lives as long as the request: FastBee keeps its state in Redis, not in HttpSession."""

    def __init__(self):
        self.id = ""
        self.attributes: dict[str, Any] = {}

    def getAttribute(self, name: str) -> Any:
        return self.attributes.get(name)

    def setAttribute(self, name: str, value: Any) -> None:
        self.attributes[name] = value

    def removeAttribute(self, name: str) -> None:
        self.attributes.pop(name, None)

    def invalidate(self) -> None:
        self.attributes.clear()

    def getId(self) -> str:
        return self.id


class ServletContext:
    def getContextPath(self) -> str:
        return ""

    def getRealPath(self, path: str) -> None:
        return None

    def getAttribute(self, name: str) -> None:
        return None


class HttpServletRequest:
    """javax.servlet.http.HttpServletRequest over one parsed request."""

    def __init__(
        self,
        method: str,
        request_uri: str,
        lookup: str,
        query_string: str,
        headers: list[tuple[str, str]],
        body: bytes,
        pairs: list[tuple[str, str]],
        files: dict[str, list[MultipartFile]],
        client: tuple[str, int] | None = None,
        port: int = 80,
        scope: dict[str, Any] | None = None,
    ):
        self.method = method
        self.request_uri = request_uri
        self.lookup = lookup
        self.query_string = query_string
        self._headers = headers
        self.body = body
        self._pairs = pairs
        self._files = files
        self._client = client
        self._port = port
        self.attributes: dict[str, Any] = {}
        self._session: HttpSession | None = None
        self.scope = scope or {}
        self.xss = False

    # --- the Starlette surface the framework utilities were written against
    @property
    def headers(self) -> Any:
        from starlette.datastructures import Headers

        return Headers(
            raw=[(key.lower().encode("latin-1"), value.encode("latin-1")) for key, value in self._headers]
        )

    @property
    def cookies(self) -> dict[str, str]:
        from http.cookies import SimpleCookie

        jar = SimpleCookie()
        for key, value in self._headers:
            if key.lower() == "cookie":
                jar.load(value)
        return {name: morsel.value for name, morsel in jar.items()}

    @property
    def client(self) -> Any:
        from starlette.datastructures import Address

        return Address(*self._client) if self._client else None

    @property
    def query_params(self) -> Any:
        from starlette.datastructures import QueryParams

        return QueryParams(self._pairs)

    def header(self, name: str, default: str | None = None) -> str | None:
        return self.getHeader(name) if self.getHeader(name) is not None else default

    # --- request line
    def getMethod(self) -> str:
        return self.method

    def getRequestURI(self) -> str:
        return self.request_uri

    def getDecodedRequestURI(self) -> str:
        return self.lookup

    def getQueryString(self) -> str:
        return self.query_string

    def getContextPath(self) -> str:
        return ""

    def getServletPath(self) -> str:
        return self.lookup

    def getPathInfo(self) -> None:
        return None

    def getScheme(self) -> str:
        """The scheme the request came in on (the ASGI server's, which is http behind uvicorn)."""
        return self.scope.get("scheme") or "http"

    def getServerName(self) -> str:
        host = self.getHeader("Host") or ""
        return _host_name(host)

    def getServerPort(self) -> int:
        host = self.getHeader("Host")
        if host is None:
            return self._port
        return _host_port(host, self._port)

    def getRequestURL(self) -> Any:
        """Request.getRequestURL: scheme, server name and port, unless it is the scheme's own."""
        scheme, port = self.getScheme(), self.getServerPort()
        authority = self.getServerName()
        if (scheme == "http" and port != 80) or (scheme == "https" and port != 443):
            authority += f":{port}"
        return _StringBuilder(f"{scheme}://{authority}{self.request_uri}")

    def getProtocol(self) -> str:
        return "HTTP/1.1"

    def getServletContext(self) -> ServletContext:
        return ServletContext()

    # --- peer
    def getRemoteAddr(self) -> str:
        return self._client[0] if self._client else ""

    def getRemoteHost(self) -> str:
        return self.getRemoteAddr()

    def getRemotePort(self) -> int:
        return self._client[1] if self._client else 0

    # --- headers
    def getHeader(self, name: str) -> str | None:
        for key, value in self._headers:
            if key.lower() == name.lower():
                return value
        return None

    def getHeaders(self, name: str) -> list[str]:
        return [value for key, value in self._headers if key.lower() == name.lower()]

    def getHeaderNames(self) -> Iterator[str]:
        seen: list[str] = []
        for key, _ in self._headers:
            if key not in seen:
                seen.append(key)
        return iter(seen)

    def getIntHeader(self, name: str) -> int:
        value = self.getHeader(name)
        if value is None:
            return -1
        try:
            return parseInt(value)
        except Exception as error:
            raise JavaError(f'For input string: "{value}"', "java.lang.NumberFormatException") from error

    # --- body
    def getContentType(self) -> str | None:
        return self.getHeader("Content-Type")

    def getCharacterEncoding(self) -> str | None:
        return _charset(self.getContentType() or "")

    def getContentLength(self) -> int:
        return len(self.body)

    def getContentLengthLong(self) -> int:
        return len(self.body)

    def getInputStream(self) -> io.BytesIO:
        return io.BytesIO(self.body)

    def getReader(self) -> io.StringIO:
        return io.StringIO(self.body.decode(self.getCharacterEncoding() or "utf-8", "replace"))

    # --- parameters
    def getParameter(self, name: str) -> str | None:
        for key, value in self._pairs:
            if key == name:
                return value
        return None

    def getParameterValues(self, name: str) -> list[str] | None:
        """The values of a parameter; under the XSS filter (XssHttpServletRequestWrapper) each one
        is passed through EscapeUtil.clean and trimmed, while getParameter and getParameterMap stay raw."""
        values = [value for key, value in self._pairs if key == name]
        if values and getattr(self, "xss", False):
            from fastbee.app.common.utils.html.escape_util import clean
            from fastbee.web.text import java_trim

            values = [java_trim(clean(value)) for value in values]
        return values or None

    def getParameterMap(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for key, value in self._pairs:
            out.setdefault(key, []).append(value)
        return out

    def getParameterNames(self) -> Iterator[str]:
        seen: list[str] = []
        for key, _ in self._pairs:
            if key not in seen:
                seen.append(key)
        return iter(seen)

    def getParameterList(self) -> list[tuple[str, str]]:
        return list(self._pairs)

    def getPart(self, name: str) -> MultipartFile | None:
        parts = self.getParts(name)
        return parts[0] if parts else None

    def getParts(self, name: str | None = None) -> list[MultipartFile]:
        if name is not None:
            return list(self._files.get(name, ()))
        return [part for parts in self._files.values() for part in parts]

    def getAttribute(self, name: str) -> Any:
        return self.attributes.get(name)

    def setAttribute(self, name: str, value: Any) -> None:
        self.attributes[name] = value

    def removeAttribute(self, name: str) -> None:
        self.attributes.pop(name, None)

    def getLocale(self) -> str:
        """The first language of Accept-Language, else the JVM's default locale (zh_CN here)."""
        header = self.getHeader("Accept-Language") or ""
        first = header.split(",")[0].split(";")[0].strip()
        return first.replace("-", "_") if first else system_locale()

    def getSession(self, create: bool = True) -> HttpSession | None:
        if self._session is None and create:
            self._session = HttpSession()
        return self._session


class HttpServletResponse:
    """javax.servlet.http.HttpServletResponse, collected by the dispatcher."""

    def __init__(self):
        self.status = 200
        self.headers: list[tuple[str, str]] = []
        self.body = bytearray()
        self.characterEncoding: str | None = None
        self._writer: PrintWriter | None = None
        self._stream: ServletOutputStream | None = None
        self.locale: str | None = None  # Content-Language, written by the connector with the headers
        self.request = None  # the request the response answers, for the redirect location
        self.was_reset = False  # reset() was called: what the filters set before the servlet is gone

    def setStatus(self, status: int) -> None:
        self.status = status

    def getStatus(self) -> int:
        return self.status

    def setHeader(self, name: str, value: Any) -> None:
        self.headers = [(key, val) for key, val in self.headers if not _same(key, name)]
        self.headers.append((name, str(value)))
        if _same(name, "Content-Type"):
            self.characterEncoding = _charset(str(value))

    def addHeader(self, name: str, value: Any) -> None:
        self.headers.append((name, str(value)))

    def setIntHeader(self, name: str, value: int) -> None:
        self.setHeader(name, value)

    def addIntHeader(self, name: str, value: int) -> None:
        self.addHeader(name, value)

    def setDateHeader(self, name: str, millis: int) -> None:
        self.setHeader(name, email.utils.formatdate(millis / 1000, usegmt=True))

    def addDateHeader(self, name: str, millis: int) -> None:
        self.addHeader(name, email.utils.formatdate(millis / 1000, usegmt=True))

    def containsHeader(self, name: str) -> bool:
        return any(_same(key, name) for key, _ in self.headers)

    def setContentType(self, content_type: str | None) -> None:
        if content_type is None:
            self.headers = [(key, val) for key, val in self.headers if not _same(key, "Content-Type")]
            return
        charset = _charset(content_type)
        if charset is not None:
            # Tomcat takes a charset parameter out of the type and renders it back, unspaced
            parts = [part.strip() for part in content_type.split(";") if not _CHARSET_PARAM.match(part)]
            self.setHeader("Content-Type", ";".join(parts))
            self.setCharacterEncoding(charset)
            return
        self.setHeader("Content-Type", content_type)

    def getContentType(self) -> str | None:
        return next((value for key, value in self.headers if _same(key, "Content-Type")), None)

    def setCharacterEncoding(self, charset: str) -> None:
        if self._writer is not None or self._stream is not None:
            return
        self.characterEncoding = charset
        content_type = self.getContentType()
        if content_type:
            parts = [part.strip() for part in content_type.split(";") if _charset(part) is None]
            self.setHeader("Content-Type", ";".join([*parts, f"charset={charset}"]))

    def getCharacterEncoding(self) -> str:
        """UTF-8: RepeatableFilter sets it on every response before the servlet runs."""
        return self.characterEncoding or "UTF-8"

    def setContentLength(self, length: int) -> None:
        self.setHeader("Content-Length", length)

    def setContentLengthLong(self, length: int) -> None:
        self.setHeader("Content-Length", length)

    def setBufferSize(self, size: int) -> None:
        pass

    def getBufferSize(self) -> int:
        return 8192

    def flushBuffer(self) -> None:
        pass

    def resetBuffer(self) -> None:
        self.body = bytearray()

    def reset(self) -> None:
        self.status = 200
        self.headers = []
        self.body = bytearray()
        self.was_reset = True

    def isCommitted(self) -> bool:
        return False

    def getOutputStream(self) -> ServletOutputStream:
        if self._writer is not None:
            raise JavaError(
                "getWriter() has already been called for this response", "java.lang.IllegalStateException"
            )
        if self._stream is None:
            self._stream = ServletOutputStream(self)
        return self._stream

    def getWriter(self) -> PrintWriter:
        if self._stream is not None:
            raise JavaError(
                "getOutputStream() has already been called for this response",
                "java.lang.IllegalStateException",
            )
        if self._writer is None:
            self._writer = PrintWriter(self)
        return self._writer

    def sendError(self, status: int, message: str | None = None) -> None:
        """Tomcat's error page for the status, with the message left out as Boot configures it."""
        from fastbee.web.tomcat import page

        self.status = status
        self.body = bytearray()
        self.headers = [
            (key, val)
            for key, val in self.headers
            if not _same(key, "Content-Type") and not _same(key, "Content-Length")
        ]
        self.setHeader("Content-Type", "text/html;charset=utf-8")
        self.addHeader("Content-Language", "en")
        self.body += page(status).encode()

    def sendRedirect(self, location: str, status: int = 302) -> None:
        """Response.sendRedirect: what was buffered goes, the status and the Location header follow;
        Boot does not ask for relative redirects, so the location is made absolute."""
        from fastbee.web.tomcat import redirect_location

        absolute = redirect_location(self.request, location) if self.request is not None else location
        self.body = bytearray()
        self.status = status
        self.setHeader("Location", absolute)

    def setLocale(self, language_tag: str) -> None:
        """Response.setLocale: Content-Language goes on the wire with the headers."""
        self.locale = language_tag

    def encodeURL(self, url: str) -> str:
        return url

    def encodeRedirectURL(self, url: str) -> str:
        return url

    def addCookie(self, cookie: Any) -> None:
        parts = [f"{cookie.name}={cookie.value}"]
        if getattr(cookie, "maxAge", -1) >= 0:
            parts.append(f"Max-Age={cookie.maxAge}")
        if getattr(cookie, "domain", None):
            parts.append(f"Domain={cookie.domain}")
        if getattr(cookie, "path", None):
            parts.append(f"Path={cookie.path}")
        if getattr(cookie, "secure", False):
            parts.append("Secure")
        if getattr(cookie, "httpOnly", False):
            parts.append("HttpOnly")
        self.addHeader("Set-Cookie", "; ".join(parts))


class ServletOutputStream:
    """javax.servlet.ServletOutputStream: what the handler writes to the response body."""

    def __init__(self, response: HttpServletResponse):
        self._response = response

    def write(self, data) -> int:
        self._response.body += bytes(data)
        return len(data)

    def print(self, value: Any) -> None:
        self.write(str(value).encode(self._response.getCharacterEncoding(), "replace"))

    def println(self, value: Any = None) -> None:
        self.print("" if value is None else value)
        self.write(b"\r\n")

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


class PrintWriter:
    """java.io.PrintWriter over the response body, in the encoding in effect when it was created."""

    def __init__(self, response: HttpServletResponse):
        self._response = response
        self._encoding = response.getCharacterEncoding()

    def _encode(self, text: str) -> None:
        self._response.body += text.encode(self._encoding, "replace")

    def write(self, value) -> None:
        self._encode(
            value if isinstance(value, str) else (chr(value) if isinstance(value, int) else str(value))
        )

    def print(self, value: Any = None) -> None:
        self._encode("null" if value is None else str(value))

    def println(self, value: Any = None) -> None:
        self.print(value)
        self._encode("\r\n")

    def append(self, value: str) -> PrintWriter:
        self._encode(value)
        return self

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


class _StringBuilder(str):
    """A String with toString(), as StringBuilder.toString() returns one."""

    def toString(self) -> str:  # noqa: N802
        return str(self)


_CHARSET_PARAM = re.compile(r"\s*charset\s*=", re.IGNORECASE)


def _charset(content_type: str) -> str | None:
    for part in content_type.split(";")[1:]:
        key, _, value = part.strip().partition("=")
        if key.lower() == "charset":
            return value.strip('"')
    return None


def _host_name(host: str) -> str:
    """The server name of a Host header, as AbstractProcessor.parseHost cuts it off the port; an
    IPv6 literal keeps its brackets ([::1]:8080)."""
    if host.startswith("["):
        return host[: host.index("]") + 1] if "]" in host else host
    return host.rsplit(":", 1)[0] if ":" in host else host


def _host_port(host: str, default: int) -> int:
    if host.startswith("["):
        port = host.rsplit("]", 1)[1] if "]" in host else ""
    else:
        port = host.rsplit(":", 1)[1] if ":" in host else ""
    try:
        return int(port) if port else default
    except ValueError:
        return default


def _same(left: str, right: str) -> bool:
    return left.lower() == right.lower()


class ResponseEntity:
    """org.springframework.http.ResponseEntity: a status, headers and a body the dispatcher writes."""

    def __init__(self, body: Any = None, status: int = 200, headers: list[tuple[str, str]] | None = None):
        self.body = body
        self.status = status
        self.headers = headers or []
