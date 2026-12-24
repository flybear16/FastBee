"""com.fastbee.sip.util.SipUtil (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/util/SipUtil.java).

The static API of the class: the SSRC pool, the ISO8601/timestamp conversions and the tag
generators.  The members that take javax.sip objects read them duck-typed, so the next batch
can hand them the ported SIP model classes."""

from __future__ import annotations

import datetime as dt
import random
import time
import traceback
import uuid
from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.web.errors import JavaError
from fastbee.web.jackson import APP_TZ
from fastbee.web.jtime import of_pattern
from fastbee.web.text import java_parse_long, java_str

DATE_FORMAT_T = "yyyy-MM-dd'T'HH:mm:ss"
DATE_FORMAT = "yyyy-MM-dd HH:mm:ss"
DEFAULT_EXEC_TIMEOUT = 20000  # Long

ssrcPrefix: str | None = None
isUsed: list[str] = []
notUsed: list[str] = []

BUSINESS_GROUP = "215"
VIRTUAL_ORGANIZATION = "216"
TREETYPE_BUSINESS_GROUP = "BusinessGroup"
TREETYPE_CIVIL_CODE = "CivilCode"


def _init() -> None:
    global notUsed, isUsed
    isUsed = []
    notUsed = []
    for i in range(1, 10000):
        if i < 10:
            notUsed.append("000" + str(i))
        elif i < 100:
            notUsed.append("00" + str(i))
        elif i < 1000:
            notUsed.append("0" + str(i))
        else:
            notUsed.append(str(i))


def getPlaySsrc(domain: str | None) -> str:  # noqa: N802
    """获取视频预览的SSRC值,第一位固定为0"""
    return "0" + _get_ssrc_prefix(domain) + _get_sn()


def getPlayBackSsrc(domain: str | None) -> str:  # noqa: N802
    """获取录像回放的SSRC值,第一位固定为1"""
    return "1" + _get_ssrc_prefix(domain) + _get_sn()


def releaseSsrc(ssrc: str) -> None:  # noqa: N802
    """释放ssrc，主要用完的ssrc一定要释放，否则会耗尽"""
    sn = _substring(ssrc, 6)
    if sn in isUsed:
        isUsed.remove(sn)  # List.remove(Object): an absent element keeps the list as it is
    notUsed.append(sn)


def _get_sn() -> str:  # 获取后四位数SN,随机数
    if len(notUsed) == 0:
        raise JavaError("ssrc已经用完")
    if len(notUsed) == 1:
        sn = notUsed[0]
        index = 0
    else:
        index = random.randrange(len(notUsed) - 1)  # new Random().nextInt(notUsed.size() - 1)
        sn = notUsed[index]
    notUsed.pop(index)
    isUsed.append(sn)
    return sn


def _get_ssrc_prefix(domain: str | None) -> str:
    global ssrcPrefix
    if ssrcPrefix is None:
        text = java_str(domain)
        if len(text) < 8:  # domain.substring(3, 8), the index out of its range
            raise JavaError(None, "java.lang.StringIndexOutOfBoundsException")
        ssrcPrefix = text[3:8]
        _init()
    return ssrcPrefix


def _substring(text: str, start: int) -> str:
    if len(text) < start:
        raise JavaError(None, "java.lang.StringIndexOutOfBoundsException")
    return text[start:]


def dateToISO8601(date) -> str:  # noqa: N802
    return date_utils.format_date(DATE_FORMAT_T, date)


def timestampToISO8601(formatTime: str) -> str:  # noqa: N802
    date = dt.datetime.fromtimestamp(_parse_long(formatTime) * 1000 / 1000, APP_TZ).replace(tzinfo=None)
    return date_utils.format_date(DATE_FORMAT_T, date)


def ISO8601Totimestamp(formatTime: str) -> int:  # noqa: N802
    try:
        parsed = of_pattern(DATE_FORMAT_T).parse_local_date_time(formatTime)
        return int(parsed.replace(tzinfo=APP_TZ).timestamp()) // 1000
    except Exception:  # ParseException: the stack trace is printed and 0 answered
        traceback.print_exc()
    return 0


def ISO8601ToDate(formatTime: str):  # noqa: N802
    try:
        return of_pattern(DATE_FORMAT_T).parse_local_date_time(formatTime)
    except Exception:
        traceback.print_exc()
        return None


def DateStringToTimestamp(formatTime: str) -> int:  # noqa: N802
    try:
        parsed = of_pattern(DATE_FORMAT).parse_local_date_time(formatTime)
        return int(parsed.replace(tzinfo=APP_TZ).timestamp()) // 1000
    except Exception:
        traceback.print_exc()
    return 0


def timestampToDate(formatTime: str):  # noqa: N802
    return dt.datetime.fromtimestamp(_parse_long(formatTime) * 1000 / 1000, APP_TZ).replace(tzinfo=None)


def safeString(val: Any) -> str:  # noqa: N802
    if val is None:
        return ""
    return java_str(val)


def getUserIdFromFromHeader(request) -> str:  # noqa: N802
    return getUserIdFromFromHeaderFrom(request.getHeader("From"))


def getUserIdFromFromHeaderFrom(fromHeader) -> str:  # noqa: N802
    """The user part of the From header's URI: address.getURI().getUser()."""
    return fromHeader.getAddress().getURI().getUser()


def getNewViaTag() -> str:  # noqa: N802
    return "z9hG4bK" + "".join(random.choice("0123456789") for _ in range(10))


def getNewFromTag() -> str:  # noqa: N802
    return uuid.uuid4().hex


def getNewTag() -> str:  # noqa: N802
    return str(_now_millis())


def _parse_long(text: str) -> int:
    return java_parse_long(text)


def _now_millis() -> int:
    return int(time.time() * 1000)


class SipUtil:
    """The class itself, its members as statics over the functions above."""

    DEFAULT_EXEC_TIMEOUT = DEFAULT_EXEC_TIMEOUT
    BUSINESS_GROUP = BUSINESS_GROUP
    VIRTUAL_ORGANIZATION = VIRTUAL_ORGANIZATION
    TREETYPE_BUSINESS_GROUP = TREETYPE_BUSINESS_GROUP
    TREETYPE_CIVIL_CODE = TREETYPE_CIVIL_CODE

    getPlaySsrc = staticmethod(getPlaySsrc)
    getPlayBackSsrc = staticmethod(getPlayBackSsrc)
    releaseSsrc = staticmethod(releaseSsrc)
    dateToISO8601 = staticmethod(dateToISO8601)
    timestampToISO8601 = staticmethod(timestampToISO8601)
    ISO8601Totimestamp = staticmethod(ISO8601Totimestamp)
    ISO8601ToDate = staticmethod(ISO8601ToDate)
    DateStringToTimestamp = staticmethod(DateStringToTimestamp)
    timestampToDate = staticmethod(timestampToDate)
    safeString = staticmethod(safeString)
    getUserIdFromFromHeader = staticmethod(getUserIdFromFromHeader)
    getUserIdFromFromHeaderFrom = staticmethod(getUserIdFromFromHeaderFrom)
    getNewViaTag = staticmethod(getNewViaTag)
    getNewFromTag = staticmethod(getNewFromTag)
    getNewTag = staticmethod(getNewTag)
