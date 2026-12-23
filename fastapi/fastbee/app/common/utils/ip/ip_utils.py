"""com.fastbee.common.utils.ip.IpUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/ip/IpUtils.java).

getIpAddr is the order FastBee trusts proxy headers in; it feeds the login log, the session and
the address lookup, so its output has to be the same text the Java backend produces.
"""

from __future__ import annotations

import ipaddress
import socket
import unicodedata
from typing import Any

from fastbee.app.common.utils import string_utils
from fastbee.web.errors import JavaError
from fastbee.web.text import java_matches, java_split, java_trim

REGX_0_255 = r"(25[0-5]|2[0-4]\d|1\d{2}|[1-9]\d|\d)"
REGX_IP = "((" + REGX_0_255 + r"\.){3}" + REGX_0_255 + ")"
REGX_IP_WILDCARD = (
    "(((\\*\\.){3}\\*)|("
    + REGX_0_255
    + "(\\.\\*){3})|("
    + REGX_0_255
    + "\\."
    + REGX_0_255
    + ")(\\.\\*){2}"
    + "|(("
    + REGX_0_255
    + "\\.){3}\\*))"
)
REGX_IP_SEG = "(" + REGX_IP + "\\-" + REGX_IP + ")"

_HEADERS = ("x-forwarded-for", "Proxy-Client-IP", "X-Forwarded-For", "WL-Proxy-Client-IP", "X-Real-IP")


def java_inet_address_text(host: str | None) -> str | None:
    """InetAddress.getHostAddress(): an IPv6 address in full form without leading zeros."""
    if host is None or ":" not in host:
        return host
    address = ipaddress.IPv6Address(host.split("%", 1)[0])
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return ":".join(format(int(group, 16), "x") for group in address.exploded.split(":"))


def remote_addr(request: Any) -> str | None:
    client = request.client
    return java_inet_address_text(client.host) if client is not None else None


def getIpAddr(request: Any = None) -> str:
    if request is None:
        return "unknown"
    ip = request.headers.get(_HEADERS[0])
    for name in _HEADERS[1:]:
        if ip is not None and len(ip) != 0 and ip.lower() != "unknown":
            break
        ip = request.headers.get(name)
    if ip is None or len(ip) == 0 or ip.lower() == "unknown":
        ip = remote_addr(request)
    return "127.0.0.1" if ip == "0:0:0:0:0:0:0:1" else getMultistageReverseProxyIp(ip)


def current_ip() -> str:
    """IpUtils.getIpAddr(): the address of the request on this thread, unknown outside a request."""
    from fastbee.web import context

    ctx = context.current()
    return getIpAddr(ctx.request if ctx is not None else None)


def internalIp(ip: str | None) -> bool:
    addr = textToNumericFormatV4(ip)
    return _internalAddr(addr) or "127.0.0.1" == ip


def _internalAddr(addr: list[int] | None) -> bool:
    """10.x.x.x/8, 172.16.x.x/12 and 192.168.x.x/16; anything that is not four bytes counts as internal.
    The Java switch falls through from 172 to 192, so 172.168.x.x is internal as well."""
    if addr is None or len(addr) < 2:
        return True
    b0, b1 = addr[0], addr[1]
    if b0 == 0x0A:
        return True
    if b0 == 0xAC and 0x10 <= b1 <= 0x1F:
        return True
    return b1 == 0xA8 and b0 in (0xAC, 0xC0)


def _parse(text: str, low: int, high: int, bits: int) -> int:
    """Long.parseLong or Integer.parseInt, then the range check the caller makes.
    A Java digit is any Unicode decimal digit (Character.digit), so １ parses as 1."""
    if text is None:
        raise JavaError(None, "java.lang.NullPointerException")
    sign = 1
    body = text
    if body[:1] in ("+", "-"):
        sign, body = -1 if body[0] == "-" else 1, body[1:]
    value = 0
    if not body:
        raise ValueError(text)
    for char in body:
        if unicodedata.category(char) != "Nd":
            raise ValueError(text)
        value = value * 10 + unicodedata.decimal(char)
        if value > 1 << 63:  # Long.parseLong stops at the first digit that overflows
            raise ValueError(text)
    value *= sign
    if value < low or value > high or not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
        raise ValueError(text)
    return value


def textToNumericFormatV4(text: str) -> list[int] | None:
    """An IPv4 address in the 1, 2, 3 or 4-part forms as its four bytes (0..255); None when it is none of them."""
    if text is None:  # ip.length() on a null
        raise JavaError(None, "java.lang.NullPointerException")
    if len(text) == 0:
        return None
    elements = text.split(".", -1)
    try:
        if len(elements) == 1:
            value = _parse(elements[0], 0, 4294967295, 64)
            raw = [
                value >> 24 & 0xFF,
                (value & 0xFFFFFF) >> 16 & 0xFF,
                (value & 0xFFFF) >> 8 & 0xFF,
                value & 0xFF,
            ]
        elif len(elements) == 2:
            first = _parse(elements[0], 0, 255, 32)
            value = _parse(elements[1], 0, 16777215, 32)
            raw = [first & 0xFF, value >> 16 & 0xFF, (value & 0xFFFF) >> 8 & 0xFF, value & 0xFF]
        elif len(elements) == 3:
            first, second = (_parse(element, 0, 255, 32) for element in elements[:2])
            value = _parse(elements[2], 0, 65535, 32)
            raw = [first & 0xFF, second & 0xFF, value >> 8 & 0xFF, value & 0xFF]
        elif len(elements) == 4:
            raw = [_parse(element, 0, 255, 32) & 0xFF for element in elements]
        else:
            return None
    except ValueError:
        return None
    return raw


def getHostIp() -> str:
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def getHostName() -> str:
    try:
        return socket.gethostname()
    except OSError:
        return "未知"


def getMultistageReverseProxyIp(ip: str | None) -> str | None:
    """Behind several proxies the first address in the list that is not "unknown" is the client's."""
    if ip is not None and ip.find(",") > 0:
        for subIp in java_trim(ip).split(","):
            if not isUnknown(subIp):
                ip = subIp
                break
    return string_utils.substring(ip, 0, 255)


def isUnknown(checkString: str | None) -> bool:
    return string_utils.isBlank(checkString) or (checkString or "").lower() == "unknown"


def isIP(ip: str | None) -> bool:
    return string_utils.isNotBlank(ip) and java_matches(REGX_IP, ip)


def isIpWildCard(ip: str | None) -> bool:
    return string_utils.isNotBlank(ip) and java_matches(REGX_IP_WILDCARD, ip)


def ipIsInWildCardNoCheck(ipWildCard: str, ip: str) -> bool:
    s1, s2 = java_split(ipWildCard, "."), java_split(ip, ".")
    for index in range(len(s1)):
        if s1[index] == "*":
            break
        if s1[index] != s2[index]:
            return False
    return True


def isIPSegment(ipSeg: str | None) -> bool:
    return string_utils.isNotBlank(ipSeg) and java_matches(REGX_IP_SEG, ipSeg)


def ipIsInNetNoCheck(iparea: str, ip: str) -> bool:
    index = iparea.index("-")
    sips, sipe, sipt = (
        java_split(iparea[:index], "."),
        java_split(iparea[index + 1 :], "."),
        java_split(ip, "."),
    )
    ips = ipe = ipt = 0
    for i in range(4):
        ips = ips << 8 | int(sips[i])
        ipe = ipe << 8 | int(sipe[i])
        ipt = ipt << 8 | int(sipt[i])
    if ips > ipe:
        ips, ipe = ipe, ips
    return ips <= ipt <= ipe


def isMatchedIp(filter: str | None, ip: str | None) -> bool:
    if string_utils.isEmpty(filter) or string_utils.isEmpty(ip):
        return False
    for iStr in java_split(filter, ";"):
        if isIP(iStr) and iStr == ip:
            return True
        if isIpWildCard(iStr) and ipIsInWildCardNoCheck(iStr, ip):
            return True
        if isIPSegment(iStr) and ipIsInNetNoCheck(iStr, ip):
            return True
    return False
