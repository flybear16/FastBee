"""Spring MVC's ResourceHttpRequestHandler over the location ResourcesConfig registers: /profile/**
is the profile directory itself, which is where the uploads are served from (avatars, images,
files the editors put in).  Measured on the Java oracle (tests/test_resources.py): the methods it
answers, conditional requests, byte ranges, and the media types, which Spring Boot's mappings give
and Spring's mime.types completes."""

from __future__ import annotations

import email.utils
import functools
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from fastbee.settings import RESOURCES
from fastbee.web import http_date
from fastbee.web.errors import JavaError
from fastbee.web.text import java_parse_long, java_trim

PREFIX = "/profile"  # Constants.RESOURCE_PREFIX, the handler pattern /profile/**
SAFE_METHODS = ("GET", "HEAD")
SUPPORTED = "GET,HEAD,OPTIONS"  # getAllowHeader
JSON = "application/json"


@dataclass
class Reply:
    """What handleRequest comes to: (status, headers in the order the handler sets them, body).
    With ``error`` set the body is Boot's error page for the status, under the same headers."""

    status: int = 200
    headers: list[tuple[str, str]] = field(default_factory=list)
    body: bytes = b""
    error: bool = False


def handles(lookup: str) -> bool:
    """The pattern /profile/**: the prefix alone and anything under it."""
    return lookup == PREFIX or lookup.startswith(PREFIX + "/")


def serve(request, response, lookup: str) -> Reply:
    """ResourceHttpRequestHandler.handleRequest, after the security chain let the request through."""
    resource = resolve(lookup[len(PREFIX) :])
    if resource is None:
        return Reply(404, error=True)
    method = request.getMethod()
    if method == "OPTIONS":
        return Reply(200, [("Allow", SUPPORTED)])
    if method not in SAFE_METHODS:
        return Reply(405, [("Allow", "GET, HEAD")], error=True)

    last_modified = resource.stat().st_mtime_ns // 1_000_000  # File.lastModified()
    headers: list[tuple[str, str]] = []

    # ServletWebRequest.checkNotModified(null, lastModified).  A read If-Unmodified-Since decides
    # alone: refused means 412, satisfied means If-Modified-Since is not looked at.  Both, as every
    # safe answer with a date, carry the file's own.
    unmodified_since = _date_header(request, "If-Unmodified-Since")
    if last_modified >= 0 and unmodified_since != -1:
        if unmodified_since < last_modified // 1000 * 1000:
            return Reply(412, [("Last-Modified", _http_date(last_modified))])
        headers.append(("Last-Modified", _http_date(last_modified)))
    else:
        modified_since = _date_header(request, "If-Modified-Since")
        if last_modified >= 0 and modified_since != -1 and modified_since >= last_modified // 1000 * 1000:
            return Reply(304, [("Last-Modified", _http_date(last_modified))])
        if last_modified > 0:
            headers.append(("Last-Modified", _http_date(last_modified)))

    media_type = media_type_of(resource.name)
    data = resource.read_bytes()
    headers.append(("Accept-Ranges", "bytes"))
    # the body is what a GET writes, for a HEAD too: Application.handle keeps it back and names its length
    if request.getHeader("Range") is None:
        headers += [("Content-Type", media_type), ("Content-Length", str(len(data)))]
        return Reply(200, headers, data)

    try:  # HttpRange.toResourceRegions: anything that does not read as byte ranges is refused
        ranges = parse_ranges(request.getHeader("Range"))
        regions = [
            region_of(span, len(data)) for span in ranges
        ]  # none at all: a multipart body of its closing line only
    except ValueError:
        return Reply(416, [*headers, ("Content-Range", f"bytes */{len(data)}")], error=True)
    if len(regions) == 1:  # ResourceRegionHttpMessageConverter.writeResourceRegion
        start, end = regions[0]
        headers += [
            ("Content-Range", f"bytes {start}-{end}/{len(data)}"),
            ("Content-Type", media_type),
            ("Content-Length", str(end - start + 1)),
        ]
        return Reply(206, headers, data[start : end + 1])
    boundary = _boundary()
    headers.append(("Content-Type", f"multipart/byteranges; boundary={boundary}"))
    parts = []
    for start, end in regions:  # writeResourceRegionCollection: streamed, so a GET goes out without a length
        parts += [
            f"\r\n--{boundary}\r\nContent-Type: {media_type}\r\nContent-Range: bytes {start}-{end}/{len(data)}\r\n\r\n".encode(),
            data[start : end + 1],
        ]
    parts.append(f"\r\n--{boundary}--".encode())
    headers.append(
        ("Transfer-Encoding", "chunked")
    )  # streamed region by region: Tomcat cannot know its length
    return Reply(206, headers, b"".join(parts))


# ---- the resource under the location


def resolve(path: str) -> Path | None:
    """PathResourceResolver.getResource: the file the request path names under the profile
    directory; nothing for an empty or invalid path, a directory, an unreadable file, or a path
    that leads out of the directory."""
    if not path.strip():  # !StringUtils.hasText(path)
        return None
    if any(part in path for part in ("WEB-INF", "META-INF", ":/", "../")):  # isInvalidPath
        return None
    directory = _profile()
    target = directory / path.lstrip("/")
    try:
        inside = os.path.commonpath(
            [os.path.realpath(target), os.path.realpath(directory)]
        ) == os.path.realpath(directory)
    except ValueError:
        return None
    if (
        not inside or not target.is_file() or not os.access(target, os.R_OK)
    ):  # isResourceUnderLocation, isReadable
        return None
    return target


@functools.cache
def _profile() -> Path:
    from fastbee.app.common.config.ruo_yi_config import RuoYiConfig

    return Path(RuoYiConfig.getProfile())


# ---- conditional requests


def _date_header(request, name: str) -> int:
    """ServletWebRequest.parseDateHeader: Tomcat's Request.getDateHeader, which refuses a value
    FastHttpDateFormat cannot read; where it does and the header carries a parameter list, the part
    before the first semicolon through Spring's own parseDateValue; -1 where no date comes of it."""
    value = request.getHeader(name)
    if value is None:
        return -1
    parsed = http_date.tomcat(value)
    if parsed is None and ";" in value:
        parsed = http_date.spring(value[: value.index(";")])
    return -1 if parsed is None else parsed


def _http_date(millis: int) -> str:
    """Tomcat's FastHttpDateFormat.formatDate: EEE, dd MMM yyyy HH:mm:ss z in GMT."""
    return email.utils.formatdate(millis // 1000, usegmt=True)


# ---- byte ranges (org.springframework.http.HttpRange)


def parse_ranges(header: str | None) -> list[tuple[int, int | None]]:
    """HttpRange.parseRanges: every comma-separated part, trimmed, as the (first, last) positions
    of a ByteRange, last None where the part names none, or as (-1, length) of a SuffixByteRange;
    nothing for an empty header, and nothing where every part is blank.  ValueError where Spring
    throws IllegalArgumentException: another unit than bytes, more than 100 parts, or a part that is
    not one or two longs around a dash."""
    if not header:  # !hasLength: no range at all, an empty list like the jar's
        return []
    if not header.startswith("bytes="):
        raise ValueError(f"Range '{header}' does not start with 'bytes='")
    tokens = [token for token in (java_trim(token) for token in header[len("bytes=") :].split(",")) if token]
    if len(tokens) > 100:
        raise ValueError(f"Too many ranges: {len(tokens)}")
    spans: list[tuple[int, int | None]] = []
    for token in tokens:
        dash = token.find("-")
        if dash > 0:
            last = None if dash + 1 == len(token) else _java_long(token[dash + 1 :])
            first = _java_long(token[:dash])
            if first < 0 or (last is not None and last < first):  # ByteRange.assertPositions
                raise ValueError("Invalid positions")
            spans.append((first, last))
        elif dash == 0:
            length = _java_long(token[1:])
            if length < 0:  # SuffixByteRange
                raise ValueError(f"Invalid suffix length: {length}")
            spans.append((-1, length))
        else:
            raise ValueError(f"Range '{token}' does not contain \"-\"")
    return spans


def _java_long(text: str) -> int:
    """Long.parseLong over the digits of a range part."""
    try:
        return java_parse_long(text)
    except JavaError as error:
        raise ValueError(error.message) from None


def region_of(span: tuple[int, int | None], length: int) -> tuple[int, int]:
    """HttpRange.toResourceRegion: the inclusive bounds of a range over a resource of ``length``
    bytes.  A range that starts past the resource's end is refused (ValueError, the handler's 416)."""
    first, last = span
    if first < 0:  # SuffixByteRange: the last ``last`` bytes, all of a shorter resource
        start = length - (last or 0) if (last or 0) < length else 0
    else:  # ByteRange: to the resource's end where the part names none or too far
        start = first
    end = (last if last is not None and last < length else length - 1) if first >= 0 else length - 1
    if (
        start >= length or start < 0 or end - start + 1 < 0
    ):  # 'position' exceeds the resource length; ResourceRegion
        raise ValueError(f"'position' exceeds the resource length {length}")
    return start, end


BOUNDARY_CHARS = (
    "-_1234567890abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"  # MimeTypeUtils.BOUNDARY_CHARS
)


def _boundary() -> str:
    """MimeTypeUtils.generateMultipartBoundaryString: 30 to 40 characters of its own alphabet."""
    return "".join(secrets.choice(BOUNDARY_CHARS) for _ in range(30 + secrets.randbelow(11)))


# ---- media types


@functools.cache
def _tables() -> tuple[dict[str, str], dict[str, str]]:
    return _context_types(), _spring_types()


def _context_types() -> dict[str, str]:
    """Spring Boot's MimeMappings.DEFAULT as MimeMappingsDump prints it: one extension=mime pair per
    line.  This is the servlet context's whole table; Tomcat lowercases the keys when it adds them."""
    types: dict[str, str] = {}
    for line in (RESOURCES / "mime" / "boot.properties").read_text("ascii").splitlines():
        extension, _, mime = line.partition("=")
        types[extension.lower()] = mime
    return types


def _spring_types() -> dict[str, str]:
    """Spring's mime.types (the httpd table): the type, then the extensions; the first type of an
    extension wins."""
    types: dict[str, str] = {}
    lines = (RESOURCES / "mime" / "spring.types").read_text("ascii").splitlines()
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        mime, *extensions = line.split()
        for extension in extensions:
            types.setdefault(extension.lower(), mime)
    return types


def media_type_of(filename: str) -> str:
    """ResourceHttpRequestHandler.getMediaType: what the servlet context answers for the file name
    (Tomcat's getMimeType: the text after the last dot, lowercased, in the context's mappings), and
    where that is nothing or octet-stream, the first type MediaTypeFactory's table lists for the
    extension.  Where neither knows it the converter's default content type goes out: octet-stream."""
    context, factory = _tables()
    media = None
    index = filename.rfind(".")
    if index >= 0:
        extension = filename[index + 1 :].lower()  # empty when the name ends with a dot: no lookup
        media = context.get(extension) if extension else None
        if media is None or media == "application/octet-stream":
            media = factory.get(extension) or media
    return media or "application/octet-stream"
