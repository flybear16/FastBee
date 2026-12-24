"""com.fastbee.sip.service.MediaAccessTokens (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/MediaAccessTokens.java).

The hook and playback tokens, in Redis over the StringRedisTemplate: a hook token pins one
media server node, a playback token scopes one stream URL for five minutes."""

from __future__ import annotations

import hmac
import re
import uuid

from fastbee.app.sip.domain.media_server import MediaServer
from fastbee.app.sip.model.video_session_info import VideoSessionInfo
from fastbee.web import container
from fastbee.web.text import java_str

HOOK_KEY = "sip:media:hook:"
PLAY_KEY = "sip:media:play:"
PLAY_PARAM = "playToken"
TOKEN = re.compile("[0-9a-f]{32}")
PLAY_TTL = 5 * 60  # Duration.ofMinutes(5), in seconds


class MediaAccessTokens:
    def __init__(self) -> None:
        self.redis = container.bean("org.springframework.data.redis.core.StringRedisTemplate")
        self.mediaServerMapper = container.bean("com.fastbee.sip.mapper.MediaServerMapper")

    def provisionHookToken(self, node: MediaServer) -> str:  # noqa: N802
        key = _hook_key(node)
        token = self.redis.opsForValue().get(key)
        if token is not None:
            return token
        token = _new_token()
        return (
            token if self.redis.opsForValue().setIfAbsent(key, token) else self.redis.opsForValue().get(key)
        )

    def allowsHook(self, nodeId: str | None, token: str | None) -> bool:  # noqa: N802
        if nodeId is None or nodeId == "" or len(nodeId) > 128 or not _valid_token(token):
            return False
        query = MediaServer()
        query.serverId = nodeId
        nodes = self.mediaServerMapper.selectMediaServerList(query)
        if len(nodes) != 1 or nodeId != nodes[0].serverId:
            return False
        expected = self.redis.opsForValue().get(_hook_key(nodes[0]))
        return expected is not None and hmac.compare_digest(expected.encode("ascii"), token.encode("ascii"))

    def issuePlayback(self, session: VideoSessionInfo) -> str:  # noqa: N802
        token = _new_token()
        self.redis.opsForValue().set(PLAY_KEY + token, _playback_scope(session), PLAY_TTL)
        return token

    def playbackUrl(self, url: str | None, token: str) -> str | None:  # noqa: N802
        if url is None:
            return None
        return url + ("&" if "?" in url else "?") + PLAY_PARAM + "=" + token

    def allowsPlayback(self, params: str | None, session: VideoSessionInfo) -> bool:  # noqa: N802
        if params is None or session is None:
            return False
        query = params[1:] if params.startswith("?") else params
        token = None
        prefix = PLAY_PARAM + "="
        for part in query.split("&"):
            if part.startswith(prefix):
                if token is not None:
                    return False
                token = part[len(prefix) :]
        return _valid_token(token) and _playback_scope(session) == (
            self.redis.opsForValue().get(PLAY_KEY + token)
        )


def _playback_scope(session: VideoSessionInfo) -> str:
    return java_str(session.mediaServerId) + "/" + java_str(session.stream) + "/" + java_str(session.ssrc)


def _hook_key(node: MediaServer) -> str:
    return HOOK_KEY + java_str(node.tenantId) + ":" + java_str(node.serverId)


def _valid_token(token: str | None) -> bool:
    return token is not None and TOKEN.fullmatch(token) is not None


def _new_token() -> str:
    return uuid.uuid4().hex
