"""com.fastbee.common.utils.ip.AddressUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/ip/AddressUtils.java)."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.constant.constants import GBK
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.http import http_utils
from fastbee.app.common.utils.ip import ip_utils
from fastbee.web.jackson import java_double
from fastbee.web.text import java_str

log = logging.getLogger("fastbee.address")

IP_URL = "http://whois.pconline.com.cn/ipJson.jsp"  # IP地址查询
UNKNOWN = "XX XX"  # 未知地址


def getRealAddressByIP(ip: str | None) -> str:
    """The address of a public IP from whois.pconline.com.cn as "<province> <city>"; 内网IP for a private one."""
    if ip_utils.internalIp(ip):  # 内网不查询
        return "内网IP"
    if RuoYiConfig.isAddressEnabled():
        try:
            rspStr = http_utils.sendGet(IP_URL, "ip=" + java_str(ip) + "&json=true", GBK)
            if string_utils.isEmpty(rspStr):
                log.error("获取地理位置异常 %s", ip)
                return UNKNOWN
            obj = json.loads(rspStr)
            if not isinstance(obj, dict):
                raise TypeError("not a JSON object")
            region, city = _string(obj.get("pro")), _string(obj.get("city"))
            return f"{java_str(region)} {java_str(city)}"
        except Exception as error:
            log.error("获取地理位置异常 %s", ip, exc_info=error)
    return UNKNOWN


def _string(value: Any) -> str | None:
    """JSONObject.getString(key): a value of another type is printed the Java way."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return java_double(value)
    return str(value)
