"""com.fastbee.common.utils.http.HttpUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/http/HttpUtils.java).

Only sendGet is ported so far; the POST methods come with the modules that call them.
A failed call returns "" after logging, as the Java code does; there is no timeout, as in Java.
"""

from __future__ import annotations

import logging
import re

import httpx

from fastbee.app.common.constant.constants import UTF8
from fastbee.app.common.utils import string_utils

log = logging.getLogger("fastbee.http")

_HEADERS = {
    "accept": "*/*",
    "connection": "Keep-Alive",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
}
_LINE_END = re.compile(r"\r\n|\r|\n")


def sendGet(url: str, param: str = "", contentType: str = UTF8) -> str:
    """GET url?param; the body is read in contentType's charset and its lines are joined without the line ends."""
    result: list[str] = []
    try:
        target = url + "?" + param if string_utils.isNotBlank(param) else url
        log.info("sendGet - %s", target)
        with httpx.Client(trust_env=False, timeout=None, follow_redirects=True) as client:
            response = client.get(target, headers=_HEADERS)
        if response.status_code < 400:  # getInputStream() throws IOException for an error status
            result = _LINE_END.split(response.content.decode(contentType, errors="replace"))
        log.info("recv - %s", "".join(result))
    except (httpx.HTTPError, OSError, LookupError, ValueError) as error:
        log.error("调用HttpUtils.sendGet IOException, url=%s,param=%s", url, param, exc_info=error)
    return "".join(result)


def sendPost(url: str, param: str, contentType: str = "application/x-www-form-urlencoded") -> str:
    """POST the param as the body, content-type as Java's two-arg sendPost defaults it; the body
    is read in UTF-8 and its lines are joined without the line ends."""
    result: list[str] = []
    try:
        log.info("sendPost - %s", url)
        headers = {**_HEADERS, "Accept-Charset": "utf-8", "Content-Type": contentType}
        with httpx.Client(trust_env=False, timeout=None, follow_redirects=True) as client:
            response = client.post(url, headers=headers, content=param.encode("utf-8"))
        if response.status_code < 400:  # getInputStream() throws IOException for an error status
            result = _LINE_END.split(response.content.decode(UTF8, errors="replace"))
        log.info("recv - %s", "".join(result))
    except (httpx.HTTPError, OSError, LookupError, ValueError) as error:
        log.error("调用HttpUtils.sendPost IOException, url=%s,param=%s", url, param, exc_info=error)
    return "".join(result)
