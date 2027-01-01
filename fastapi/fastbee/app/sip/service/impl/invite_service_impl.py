"""com.fastbee.sip.service.impl.InviteServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/InviteServiceImpl.java)."""


from __future__ import annotations

import logging

from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.web import container
from fastbee.web.text import java_str

log = logging.getLogger("com.fastbee.sip.service.impl.InviteServiceImpl")


def _type_name(type) -> str:  # noqa: A002
    """type != null ? type.name() : "*": a SessionType read back from Redis is the plain string
    the cache stored; str() is its name either way."""
    return "*" if type is None else java_str(type)


class InviteServiceImpl:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # noqa: N806

    def updateInviteInfo(self, sinfo, inviteInfo) -> None:  # noqa: N802
        invite = self.getInviteInfo(sinfo.type, sinfo.deviceId, sinfo.channelId, sinfo.stream)
        if invite is None:
            log.info(
                "[更新Invite信息]，未从缓存中读取到Invite信息： deviceId: %s, channel: %s, stream: %s",
                sinfo.deviceId,
                sinfo.channelId,
                sinfo.stream,
            )
            invite = inviteInfo
        if inviteInfo.ssrc is not None:
            invite.ssrc = inviteInfo.ssrc
        if inviteInfo.callId is not None:
            invite.callId = inviteInfo.callId
        if inviteInfo.port != 0:
            invite.port = inviteInfo.port

        key = RedisKeyBuilder.buildInviteCacheKey(
            _type_name(sinfo.type),
            sinfo.deviceId if sinfo.deviceId is not None else "*",
            sinfo.channelId if sinfo.channelId is not None else "*",
            sinfo.stream if sinfo.stream is not None else "*",
            inviteInfo.ssrc if inviteInfo.ssrc is not None else "*",
        )
        self.redisCache.setCacheObject(key, invite)

    def getInviteInfo(self, type, deviceId: str | None, channelId: str | None, stream: str | None):  # noqa: A002, N802
        key = RedisKeyBuilder.buildInviteCacheKey(
            _type_name(type),
            deviceId if deviceId is not None else "*",
            channelId if channelId is not None else "*",
            stream if stream is not None else "*",
            "*",
        )
        scanResult = self.redisCache.scan(key)
        if len(scanResult) == 0:
            return None
        if len(scanResult) != 1:
            log.warn("[获取InviteInfo] 发现 key: %s存在多条", key)

        return self.redisCache.getCacheObject(scanResult[0])

    def getInviteInfoAll(  # noqa: N802
        self,
        type,
        deviceId: str | None,
        channelId: str | None,
        stream: str | None,  # noqa: A002
    ) -> list:
        key = RedisKeyBuilder.buildInviteCacheKey(
            _type_name(type),
            deviceId if deviceId is not None else "*",
            channelId if channelId is not None else "*",
            stream if stream is not None else "*",
            "*",
        )
        scanResult = self.redisCache.scan(key)
        if len(scanResult) != 1:
            log.warn("[获取InviteInfo] 发现 key: %s存在多条", key)
        if len(scanResult) > 0:
            list_: list = []
            for keyObj in scanResult:
                list_.append(self.redisCache.getCacheObject(keyObj))
            return list_
        return []

    def getInviteInfoBySSRC(self, ssrc: str):  # noqa: N802
        key = RedisKeyBuilder.buildInviteCacheKey("*", "*", "*", "*", ssrc)
        scanResult = self.redisCache.scan(key)
        if len(scanResult) != 1:
            return None
        return self.redisCache.getCacheObject(scanResult[0])

    def removeInviteInfo(  # noqa: N802
        self,
        type,
        deviceId: str | None,
        channelId: str | None,
        stream: str | None,  # noqa: A002
    ) -> None:
        scanKey = RedisKeyBuilder.buildInviteCacheKey(
            _type_name(type),
            deviceId if deviceId is not None else "*",
            channelId if channelId is not None else "*",
            stream if stream is not None else "*",
            "*",
        )
        scanResult = self.redisCache.scan(scanKey)
        if len(scanResult) > 0:
            for keyObj in scanResult:
                key = keyObj
                inviteInfo = self.redisCache.getCacheObject(key)
                if inviteInfo is None:
                    continue
                self.redisCache.deleteObject(key)
