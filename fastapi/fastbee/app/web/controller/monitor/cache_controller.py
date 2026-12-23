"""com.fastbee.web.controller.monitor.CacheController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/monitor/CacheController.java):
the Redis cache monitor.  It works through the StringRedisTemplate, so what it answers is raw:
the INFO replies parsed into Properties, the key names sorted, a value as the string it is stored
as."""

from __future__ import annotations

from fastbee.app.common.constant.cache_constants import (
    CAPTCHA_CODE_KEY,
    LOGIN_TOKEN_KEY,
    PWD_ERR_CNT_KEY,
    RATE_LIMIT_KEY,
    REPEAT_SUBMIT_KEY,
    SYS_CONFIG_KEY,
    SYS_DICT_KEY,
)
from fastbee.app.common.utils import string_utils
from fastbee.app.system.domain.sys_cache import SysCache
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, HashMap

STRING_REDIS_TEMPLATE = "org.springframework.data.redis.core.StringRedisTemplate"


class CacheController:
    def __init__(self) -> None:
        self.redisTemplate = container.bean(STRING_REDIS_TEMPLATE)
        self.caches = [
            SysCache(cacheName=LOGIN_TOKEN_KEY, remark="用户信息"),
            SysCache(cacheName=SYS_CONFIG_KEY, remark="配置信息"),
            SysCache(cacheName=SYS_DICT_KEY, remark="数据字典"),
            SysCache(cacheName=CAPTCHA_CODE_KEY, remark="验证码"),
            SysCache(cacheName=REPEAT_SUBMIT_KEY, remark="防重提交"),
            SysCache(cacheName=RATE_LIMIT_KEY, remark="限流处理"),
            SysCache(cacheName=PWD_ERR_CNT_KEY, remark="密码错误次数"),
        ]

    def getInfo(self) -> AjaxResult:  # noqa: N802
        info = self.redisTemplate.info()
        commandStats = self.redisTemplate.info("commandstats")
        dbSize = self.redisTemplate.dbSize()
        result = HashMap(info=info, dbSize=dbSize)
        pieList = []
        for key in commandStats.stringPropertyNames():
            data = HashMap(
                name=string_utils.removeStart(key, "cmdstat_"),
                value=string_utils.substringBetween(commandStats.getProperty(key), "calls=", ",usec"),
            )
            pieList.append(data)
        result["commandStats"] = pieList
        return AjaxResult.success(result)

    def cache(self) -> AjaxResult:
        return AjaxResult.success(self.caches)

    def getCacheKeys(self, cacheName: str) -> AjaxResult:  # noqa: N802
        cacheKeys = self.redisTemplate.keys(cacheName + "*")
        return AjaxResult.success(sorted(cacheKeys))  # new TreeSet<>(cacheKeys)

    def getCacheValue(self, cacheName: str, cacheKey: str) -> AjaxResult:  # noqa: N802
        cacheValue = self.redisTemplate.opsForValue().get(cacheKey)
        return AjaxResult.success(
            SysCache(
                cacheName=string_utils.replace(cacheName, ":", ""),
                cacheKey=string_utils.replace(cacheKey, cacheName, ""),
                cacheValue=cacheValue,
            )
        )

    def clearCacheName(self, cacheName: str) -> AjaxResult:  # noqa: N802
        cacheKeys = self.redisTemplate.keys(cacheName + "*")
        self.redisTemplate.delete(cacheKeys)
        return AjaxResult.success()

    def clearCacheKey(self, cacheKey: str) -> AjaxResult:  # noqa: N802
        self.redisTemplate.delete(cacheKey)
        return AjaxResult.success()

    def clearCacheAll(self) -> AjaxResult:  # noqa: N802
        cacheKeys = self.redisTemplate.keys("*")
        self.redisTemplate.delete(cacheKeys)
        return AjaxResult.success()
