"""com.fastbee.framework.aspectj.RateLimiterAspect (springboot/fastbee-framework/src/main/java/com/fastbee/framework/aspectj/RateLimiterAspect.java)
and the @RateLimiter annotation of com.fastbee.common.annotation (default key
CacheConstants.RATE_LIMIT_KEY, time 60 s, count 100, LimitType.DEFAULT).

The aspect runs before a handler that carries @RateLimiter: the combine key is built from the
annotation's key, the request's user (or IP), the declaring class and the method, and the limit
script of RedisConfig.limitScriptText() counts one more hit.  Over the count it throws
ServiceException("访问过于频繁，请稍候再试"); anything else the script breaks on becomes the
RuntimeException("服务器限流异常，请稍候再试") its catch rethrows.
"""

from __future__ import annotations

import logging
from typing import Any

from fastbee.app.common.constant.cache_constants import RATE_LIMIT_KEY
from fastbee.app.common.utils import security_utils
from fastbee.app.common.utils.ip import ip_utils
from fastbee.web import errors

log = logging.getLogger("fastbee")

# RedisConfig.limitScriptText(), inline in the @Bean of DefaultRedisScript<Long>
LIMIT_SCRIPT = (
    "local key = KEYS[1]\n"
    "local count = tonumber(ARGV[1])\n"
    "local time = tonumber(ARGV[2])\n"
    "local current = redis.call('get', key);\n"
    "if current and tonumber(current) > count then\n"
    "    return tonumber(current);\n"
    "end\n"
    "current = redis.call('incr', key)\n"
    "if tonumber(current) == 1 then\n"
    "    redis.call('expire', key, time)\n"
    "end\n"
    "return tonumber(current);"
)


class RateLimiter:
    """One @RateLimit annotation as the inventory has it."""

    def __init__(self, annotation: dict):
        self.key: str = _string(annotation.get("key"), RATE_LIMIT_KEY)
        self.time: int = int(annotation.get("time", 60))
        self.count: int = int(annotation.get("count", 100))
        self.limitType: str = (annotation.get("limitType") or "LimitType.DEFAULT").split(".")[-1]

    def limit_type(self, name: str) -> bool:
        return self.limitType == name


def _string(raw: Any, default: str) -> str:
    """A string literal of the source, without its quotes; a value that is not one as it is."""
    if raw is None:
        return default
    text = str(raw)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" else text


def doBefore(endpoint, annotation: dict) -> None:
    """@Before("@annotation(rateLimiter)")."""
    rateLimiter = RateLimiter(annotation)  # noqa: N806
    time = rateLimiter.time
    count = rateLimiter.count

    combineKey = getCombineKey(rateLimiter, endpoint)  # noqa: N806
    try:
        number = _execute_script(combineKey, count, time)
        if number is None or number > count:
            raise errors.ServiceException("访问过于频繁，请稍候再试")
        log.info("限制请求'%s',当前请求'%s',缓存key'%s'", count, number, combineKey)
    except errors.ServiceException:
        raise
    except Exception:
        raise RuntimeException("服务器限流异常，请稍候再试")


class RuntimeException(errors.JavaError):
    """java.lang.RuntimeException with the text the aspect gives it."""

    def __init__(self, message: str | None):
        super().__init__(message, "java.lang.RuntimeException")


def getCombineKey(rateLimiter: RateLimiter, endpoint) -> str:  # noqa: N802
    stringBuffer = rateLimiter.key
    if rateLimiter.limit_type("IP"):
        stringBuffer += ip_utils.getIpAddr() + "-"
    elif rateLimiter.limit_type("USER"):
        stringBuffer += _user_id_text() + "-"
    # targetClass.getName() of the method the annotation sits on
    stringBuffer += endpoint.controller + "-" + endpoint.action
    return stringBuffer


def _user_id_text() -> str:
    """SecurityUtils.getUserId() in the key: the null Long reads "null", as String.valueOf does."""
    from fastbee.web.text import java_str

    return java_str(security_utils.getUserId())


def _execute_script(combineKey: str, count: int, time: int) -> int | None:
    """redisTemplate.execute(limitScript, singletonList(combineKey), count, time): the script's
    return, which the RedisTemplate converts to a Long (a null reply stays null)."""
    cache = _bean("com.fastbee.common.core.redis.RedisCache")
    raw = cache.redisTemplate.eval(LIMIT_SCRIPT, 1, combineKey, count, time)
    return None if raw is None else int(raw)


def _bean(name: str):
    from fastbee.web import container

    return container.bean(name)
