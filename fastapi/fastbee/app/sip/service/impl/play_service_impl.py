"""com.fastbee.sip.service.impl.PlayServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/PlayServiceImpl.java)."""

from __future__ import annotations

import logging
import threading

from fastbee.fastjson import get_boolean, get_integer
from fastbee.web import container
from fastbee.web.errors import AccessDenied

log = logging.getLogger("com.fastbee.sip.service.impl.PlayServiceImpl")

STREAM_START_TIMEOUT = 15 * 1000  # TimeUnit.SECONDS.toMillis(15)

_STRIPES = 1024  # Striped.lazyWeakLock(1024)
_stream_locks: dict[int, threading.RLock] = {}
_stream_locks_guard = threading.Lock()


def _lock(streamId: str) -> threading.RLock:  # noqa: N803, N802
    """Striped<Lock>.get(streamId): one of 1024 lazy locks, by the key's stripe."""
    stripe = hash(streamId) % _STRIPES
    with _stream_locks_guard:
        lock = _stream_locks.get(stripe)
        if lock is None:
            lock = threading.RLock()
            _stream_locks[stripe] = lock
        return lock


class PlayServiceImpl:
    def __init__(self) -> None:
        self.sipCmd = container.bean("com.fastbee.sip.server.ISipCmd")
        self.zmlHookService = container.bean("com.fastbee.sip.service.IZmlHookService")  # noqa: N806
        self.streamSession = container.bean("com.fastbee.sip.server.VideoSessionManager")  # noqa: N806
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N806
        self.mediaServerService = container.bean("com.fastbee.sip.service.IMediaServerService")  # noqa: N806
        self.zlmApiUtils = container.bean("com.fastbee.sip.util.ZlmApiUtils")  # noqa: N806

    def play(self, deviceId: str, channelId: str, record: bool):
        dev = self.sipDeviceService.selectSipDeviceBySipId(deviceId)
        if dev is None:
            log.error("play dev is null,deviceId:%s,channelId:%s", deviceId, channelId)
            return None
        streamId = ("gb_playrecord_%s_%s" if record else "gb_play_%s_%s") % (deviceId, channelId)
        lock = _lock(streamId)
        with lock:
            session = self.streamSession.getSessionInfo(deviceId, channelId, streamId, None)
            if session is not None:
                active = session.recording if record else session.pushing
                waiting = int(now_millis()) - session.playRequestedAt
                if not active and session.port > 0 and waiting >= 0 and waiting < STREAM_START_TIMEOUT:
                    return self.zmlHookService.updateStream(session)
                media = self.mediaServerService.selectMediaServerByServerId(session.mediaServerId)
                rtpInfo = self.zlmApiUtils.getRtpInfo(media, streamId)
                if (
                    active
                    and rtpInfo is not None
                    and get_integer(rtpInfo, "code") == 0
                    and get_boolean(rtpInfo, "exist")
                    and get_integer(rtpInfo, "local_port") > 0
                ):
                    return self.zmlHookService.updateStream(session)
                self.sipCmd.streamByeCmd(dev, channelId, streamId, None)
            return self.zmlHookService.updateStream(self.sipCmd.playStreamCmd(dev, channelId, record))

    def closeStream(self, deviceId: str, channelId: str, streamId: str) -> str:  # noqa: N802
        if not _objects_equals("gb_play_%s_%s" % (deviceId, channelId), streamId):
            raise AccessDenied("视频流与设备通道不匹配")
        session = self.streamSession.getSessionInfo(deviceId, channelId, streamId, "play")
        if (
            session is None
            or not _objects_equals(deviceId, session.deviceId)
            or not _objects_equals(channelId, session.channelId)
            or not _objects_equals(streamId, session.stream)
        ):
            return ""
        mediaInfo = self.mediaServerService.selectMediaServerByServerId(session.mediaServerId)
        if mediaInfo is None:
            return ""
        ret = self.zlmApiUtils.getMediaList(mediaInfo, "rtp", "rtmp", streamId)
        # A close request may arrive while another player is the only remaining reader.
        if ret is not None and get_integer(ret, "code") == 0 and get_integer(ret, "totalReaderCount") == 0:
            dev = self.sipDeviceService.selectSipDeviceBySipId(deviceId)
            if dev is not None:
                self.sipCmd.streamByeCmd(dev, channelId, streamId, None)
        return ""


def now_millis() -> int:
    import time

    return int(time.time() * 1000)


def _objects_equals(left, right) -> bool:
    return (left == right) if (left is not None and right is not None) else left is right
