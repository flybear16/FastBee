"""com.fastbee.sip.server.VideoSessionManager (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/VideoSessionManager.java).

The stream sessions in Redis, keyed by device, channel, stream and ssrc.  The in-memory
``sessionMap`` of ClientTransactions is a plain dict here: a SIP ClientTransaction is an opaque
value the SIP layer of the next batch puts in and takes back out."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.sip.enums.session_type import SessionType
from fastbee.app.sip.model.invite_info import InviteInfo
from fastbee.app.sip.model.video_session_info import VideoSessionInfo
from fastbee.app.sip.util.sip_util import getPlayBackSsrc, getPlaySsrc
from fastbee.web import container


def _is_empty(value: Any) -> bool:
    """Spring's ObjectUtils.isEmpty: null, an empty CharSequence, array, Collection or Map."""
    if value is None:
        return True
    if isinstance(value, str):
        return len(value) == 0
    if isinstance(value, (list, tuple, dict, set, frozenset)):
        return len(value) == 0
    return False


def _objects_equals(left: Any, right: Any) -> bool:
    return (left == right) if (left is not None and right is not None) else left is right


class VideoSessionManager:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.sessionMap: dict[str, Any] = {}  # ConcurrentHashMap<String, ClientTransaction>

    def createPlaySsrc(self, domain: str) -> str:  # noqa: N802
        return getPlaySsrc(domain)

    def createPlayBackSsrc(self, domain: str) -> str:  # noqa: N802
        return getPlayBackSsrc(domain)

    def put(self, info: VideoSessionInfo, client: Any) -> None:
        ssrc = info.ssrc
        if info.type == SessionType.play or info.type == SessionType.playrecord:
            ssrc = str(info.type)  # info.getType().name()
        key = RedisKeyBuilder.buildStreamCacheKey(info.deviceId, info.channelId, info.stream, ssrc)
        self.redisCache.setCacheObject(key, info)
        if not _is_empty(client):
            key = RedisKeyBuilder.buildStreamCacheKey(info.deviceId, info.channelId, info.stream, info.ssrc)
            self.sessionMap[key] = client

    def getclientTransaction(self, info: VideoSessionInfo, invite: InviteInfo | None = None):  # noqa: N802
        if invite is None:
            key = RedisKeyBuilder.buildStreamCacheKey(info.deviceId, info.channelId, info.stream, info.ssrc)
            return self.sessionMap.get(key)
        key = RedisKeyBuilder.buildStreamCacheKey(info.deviceId, info.channelId, info.stream, invite.ssrc)
        return self.sessionMap.get(key)

    def getSessionInfo(  # noqa: N802
        self, deviceId: str | None, channelId: str | None, stream: str | None, callId: str | None
    ) -> VideoSessionInfo | None:
        if _is_empty(deviceId):
            deviceId = "*"
        if _is_empty(channelId):
            channelId = "*"
        if _is_empty(stream):
            stream = "*"
        if _is_empty(callId):
            callId = "*"
        key = RedisKeyBuilder.buildStreamCacheKey(deviceId, channelId, stream, callId)
        scanResult = self.redisCache.scan(key)
        if len(scanResult) == 0:
            return None
        return self.redisCache.getCacheObject(scanResult[0])

    def getSessionInfoByCallId(self, callId: str | None) -> VideoSessionInfo | None:  # noqa: N802
        if _is_empty(callId):
            return None
        key = RedisKeyBuilder.buildStreamCacheKey("*", "*", "*", callId)
        scanResult = self.redisCache.scan(key)
        if len(scanResult) > 0:
            return self.redisCache.getCacheObject(scanResult[0])
        return None

    def getSessionInfoBySSRC(self, SSRC: str | None) -> VideoSessionInfo | None:  # noqa: N803
        if _is_empty(SSRC):
            return None
        key = RedisKeyBuilder.buildStreamCacheKey("*", "*", SSRC, "*")
        scanResult = self.redisCache.scan(key)
        if len(scanResult) > 0:
            return self.redisCache.getCacheObject(scanResult[0])
        return None

    def getSessionInfoForAll(  # noqa: N802
        self, deviceId: str | None, channelId: str | None, stream: str | None, callId: str | None
    ) -> list:
        if _is_empty(deviceId):
            deviceId = "*"
        if _is_empty(channelId):
            channelId = "*"
        if _is_empty(stream):
            stream = "*"
        if _is_empty(callId):
            callId = "*"
        key = RedisKeyBuilder.buildStreamCacheKey(deviceId, channelId, stream, callId)
        scanResult = self.redisCache.scan(key)
        if len(scanResult) == 0:
            return []
        result = []
        for keyObj in scanResult:
            result.append(self.redisCache.getCacheObject(keyObj))
        return result

    def getMediaServerId(self, deviceId: str, channelId: str, stream: str) -> str | None:  # noqa: N802
        ssrcTransaction = self.getSessionInfo(deviceId, channelId, None, stream)
        if ssrcTransaction is None:
            return None
        return ssrcTransaction.mediaServerId

    def getSSRC(self, deviceId: str, channelId: str, stream: str) -> str | None:  # noqa: N802
        ssrcTransaction = self.getSessionInfo(deviceId, channelId, None, stream)
        if ssrcTransaction is None:
            return None
        return ssrcTransaction.ssrc

    def remove(self, deviceId: str, channelId: str, stream: str, callId: str | None = None) -> None:
        if callId is None:  # the (deviceId, channelId, stream) overload
            self._remove_by_stream(deviceId, channelId, stream)
            return
        key = RedisKeyBuilder.buildStreamCacheKey(deviceId, channelId, stream, callId)
        if not _objects_equals(callId, "play"):
            self.redisCache.deleteObject(key)
        self.sessionMap.pop(key, None)

    def _remove_by_stream(self, deviceId: str, channelId: str, stream: str) -> None:
        sinfoList = self.getSessionInfoForAll(deviceId, channelId, stream, None)
        if sinfoList is None or len(sinfoList) == 0:
            return
        for sinfo in sinfoList:
            key = RedisKeyBuilder.buildStreamCacheKey(deviceId, channelId, stream, sinfo.ssrc)
            if sinfo.type != SessionType.play:
                self.redisCache.deleteObject(key)
            self.sessionMap.pop(key, None)

    def removeByCallId(self, deviceId: str, channelId: str, callId: str) -> None:  # noqa: N802
        sinfo = self.getSessionInfo(deviceId, channelId, None, callId)
        if sinfo is None:
            return
        key = RedisKeyBuilder.buildStreamCacheKey(deviceId, channelId, sinfo.stream, sinfo.ssrc)
        if sinfo.type != SessionType.play:
            self.redisCache.deleteObject(key)
        self.sessionMap.pop(key, None)

    def getAllSsrc(self) -> list | None:  # noqa: N802
        allkey = RedisKeyBuilder.buildStreamCacheKey("*", "*", "*", "*")
        scanResult = self.redisCache.scan(allkey)
        if len(scanResult) == 0:
            return None
        result = []
        for key in scanResult:
            result.append(self.redisCache.getCacheObject(key))
        return result
