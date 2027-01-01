"""com.fastbee.iot.service.impl.AuthStateRedisCache (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/AuthStateRedisCache.java):
the JustAuth state cache over RedisCache; just_auth's _getRealState caches through this
bean, so containsKey is the live state check of the oauth callback."""

from __future__ import annotations

from fastbee.app.common.utils.sign import md5_utils
from fastbee.web import container

_TIMEOUT_MILLIS = 180000  # me.zhyd.oauth.cache.AuthCacheConfig.timeout, 3 minutes


class AuthStateRedisCache:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def cache(self, key: str, value: str) -> None:
        from fastbee.app.common.core.redis.redis_cache import MILLISECONDS

        self.redisCache.setCacheObject(key, self._getValue(value), _TIMEOUT_MILLIS, MILLISECONDS)

    def cacheWithTimeout(self, key: str, value: str, timeout: int) -> None:
        from fastbee.app.common.core.redis.redis_cache import MILLISECONDS

        self.redisCache.setCacheObject(key, self._getValue(value), timeout, MILLISECONDS)

    def get(self, key: str) -> str | None:
        return self.redisCache.getCacheObject(key)

    def containsKey(self, key: str) -> bool:  # noqa: N802
        return self.redisCache.containsKey(key)

    def _getValue(self, oldState: str) -> str:  # noqa: N802
        import time

        return md5_utils.hash(oldState + str(int(time.time() * 1000)))
