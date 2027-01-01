"""com.fastbee.sip.service.impl.SipCacheServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/SipCacheServiceImpl.java)."""


from __future__ import annotations

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.web import container


class SipCacheServiceImpl:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # noqa: N806

    def getCSEQ(self, serverSipId: str) -> int:  # noqa: N802
        key = RedisKeyBuilder.buildSipCSEQCacheKey(serverSipId)
        result = self.redisCache.incr(key, 1)
        if result > 2147483647:  # Integer.MAX_VALUE
            self.redisCache.setCacheObject(key, 1)
            result = 1
        return result

    def updateMediaInfo(self, mediaServerConfig) -> None:  # noqa: N802
        self.redisCache.setCacheObject(FastBeeConstant.REDIS.DEFAULT_MEDIA_CONFIG, mediaServerConfig)
