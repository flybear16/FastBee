"""com.fastbee.sip.service.impl.ZmlHookServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/ZmlHookServiceImpl.java)."""

from __future__ import annotations

import logging
import re

from fastbee.app.sip.model.stream import Stream
from fastbee.fastjson import get_boolean, get_integer, get_string
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.jackson import HashMap
from fastbee.web.text import java_str

log = logging.getLogger("com.fastbee.sip.service.impl.ZmlHookServiceImpl")

_STREAM_ID = re.compile("[a-zA-Z0-9_-]{1,256}")


def _type(sinfo) -> str:
    """A SessionType field, read back from the cache as the plain string it stored."""
    return java_str(sinfo.type)


class ZmlHookServiceImpl:
    def __init__(self) -> None:
        self.videoSessionManager = container.bean(  # noqa: N806
            "com.fastbee.sip.server.VideoSessionManager"
        )
        self.mediaServerService = container.bean("com.fastbee.sip.service.IMediaServerService")  # noqa: N806
        self.sipCmd = container.bean("com.fastbee.sip.server.ISipCmd")  # noqa: N806
        self.zlmApiUtils = container.bean("com.fastbee.sip.util.ZlmApiUtils")  # noqa: N806
        self.mediaAccessTokens = container.bean("com.fastbee.sip.service.MediaAccessTokens")  # noqa: N806

    def onHttpAccess(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        ret = HashMap()
        ret["code"] = 0
        ret["path"] = ""
        ret["second"] = 0
        path = get_string(json, "path")
        error = ""
        if (
            path is None
            or "\\" in path
            or "//" in path
            or "/./" in path
            or "/../" in path
            or path.endswith("/.")
            or path.endswith("/..")
            or path == "/rtp"
            or path == "/rtp/"
        ):
            error = "Unauthorized"
        elif path.startswith("/rtp/"):
            parts = path.split("/", 4)  # path.split("/", 4)
            session = (
                self.findSession(get_string(json, "mediaServerId"), parts[2]) if len(parts) == 4 else None
            )
            if not self.mediaAccessTokens.allowsPlayback(get_string(json, "params"), session):
                error = "Unauthorized"
        ret["err"] = error
        return ret

    def onPlay(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        id = get_string(json, "id")  # noqa: A001, F841
        schema = get_string(json, "schema")
        app = get_string(json, "app")
        streamId = get_string(json, "stream")
        sinfo = self.findRtpSession(json)
        ret = HashMap()
        if not self.mediaAccessTokens.allowsPlayback(get_string(json, "params"), sinfo):
            log.warn(
                "[ZLM HOOK] 播放鉴权拒绝 mediaServerId=%s, app=%s, stream=%s", mediaServerId, app, streamId
            )
            ret["code"] = 401
            ret["msg"] = "Unauthorized"
            return ret
        log.debug("[ZLM HOOK] 播放鉴权通过, %s %s->%s->%s/%s", mediaServerId, id, schema, app, streamId)
        ret["code"] = 0
        ret["msg"] = "success"
        if sinfo.pushing:
            sinfo.onPlaytime = sinfo.onPlaytime + 1
            self.videoSessionManager.put(sinfo, None)
        return ret

    def findRtpSession(self, json: HashMap):  # noqa: N802
        if get_string(json, "app") != "rtp" or get_string(json, "vhost") != "__defaultVhost__":
            return None
        return self.findSession(get_string(json, "mediaServerId"), get_string(json, "stream"))

    def findSession(self, mediaServerId: str | None, streamId: str | None):  # noqa: N802
        if mediaServerId is None or streamId is None or _STREAM_ID.fullmatch(streamId) is None:
            return None
        session = self.videoSessionManager.getSessionInfoBySSRC(streamId)
        return (
            session
            if session is not None and streamId == session.stream and mediaServerId == session.mediaServerId
            else None
        )

    def onPublish(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        id = get_string(json, "id")  # noqa: A001, F841
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        schema = get_string(json, "schema")
        app = get_string(json, "app")
        streamId = get_string(json, "stream")
        ret = HashMap()
        sinfo = self.findRtpSession(json)
        if sinfo is not None:
            log.warn("[ZLM HOOK] 推流鉴权, %s->%s->%s/%s", mediaServerId, schema, app, streamId)
            ret["code"] = 0
            ret["msg"] = "success"
            type_ = _type(sinfo)
            if type_ == "play":
                ret["enable_fmp4"] = True
                ret["enable_hls"] = True
                ret["enable_rtmp"] = True
                ret["enable_rtsp"] = True
            elif type_ == "playrecord":
                ret["enable_rtmp"] = True
                ret["enable_hls"] = True
                ret["enable_mp4"] = True
                ret["enable_audio"] = True
                ret["mp4_max_second"] = 30
                ret["mp4_as_player"] = True
                ret["mp4_save_path"] = "/opt/media/bin/www"
                sinfo.recording = True
            elif type_ == "playback":
                ret["enable_fmp4"] = True
                ret["enable_hls"] = True
                ret["enable_rtmp"] = True
            elif type_ == "download":
                # 开启录像，默认60s
                ret["enable_mp4"] = True
                ret["enable_audio"] = True
                ret["mp4_max_second"] = 30
                ret["mp4_save_path"] = "/opt/media/bin/www"
            sinfo.pushing = True
            self.videoSessionManager.put(sinfo, None)
        else:
            log.warn("[ZLM HOOK] 推流鉴权失败, %s->%s->%s/%s", mediaServerId, schema, app, streamId)
            ret["code"] = 401
            ret["msg"] = "Unauthorized"
        return ret

    def onStreamNoneReader(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        schema = get_string(json, "schema")
        app = get_string(json, "app")
        streamId = get_string(json, "stream")
        log.warn("[ZLM HOOK] 流无人观看, %s->%s->%s/%s", mediaServerId, schema, app, streamId)
        ret = HashMap()
        sinfo = self.findRtpSession(json)
        if sinfo is not None:
            ret["code"] = 0
            if _type(sinfo) in ("playrecord", "download"):
                ret["close"] = False
            else:
                ret["close"] = True
        return ret

    def onStreamNotFound(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        id = get_string(json, "id")  # noqa: A001, F841
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        schema = get_string(json, "schema")
        app = get_string(json, "app")
        streamId = get_string(json, "stream")
        log.warn("[ZLM HOOK] 流未找到, %s %s->%s->%s/%s", mediaServerId, id, schema, app, streamId)
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onStreamChanged(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        regist = get_boolean(json, "regist")
        if regist is None:  # boolean regist = json.getBoolean("regist"): the null unbox
            raise NullPointerException()
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        schema = get_string(json, "schema")
        app = get_string(json, "app")
        streamId = get_string(json, "stream")
        sinfo = self.findRtpSession(json)
        if sinfo is not None:
            if regist:
                log.info("[ZLM HOOK] 流注册, %s->%s->%s/%s", mediaServerId, schema, app, streamId)
                if schema == "rtsp" and _type(sinfo) == "play":
                    mediaInfo = self.mediaServerService.selectMediaServerByServerId(sinfo.mediaServerId)
                    if mediaInfo is not None:
                        streamUrl = "rtsp://127.0.0.1:%s/rtp/%s" % (
                            java_str(mediaInfo.portRtsp),
                            java_str(sinfo.stream),
                        )
                        fileName = java_str(sinfo.deviceId) + "_" + java_str(sinfo.channelId) + ".jpg"
                        self.zlmApiUtils.getSnap(
                            mediaInfo,
                            self.mediaAccessTokens.playbackUrl(
                                streamUrl, self.mediaAccessTokens.issuePlayback(sinfo)
                            ),
                            15,
                            1,
                            fileName,
                        )
                sinfo.pushing = True
            else:
                log.info("[ZLM HOOK] 流注销, %s->%s->%s/%s", mediaServerId, schema, app, streamId)
                if sinfo is not None:
                    if sinfo.pushing:
                        sinfo.pushing = False
                    if sinfo.recording:
                        sinfo.recording = False
            self.videoSessionManager.put(sinfo, None)
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onFlowReport(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        id = get_string(json, "id")  # noqa: A001, F841
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        schema = get_string(json, "schema")
        app = get_string(json, "app")
        streamId = get_string(json, "stream")
        duration = get_integer(json, "duration")
        if duration is None:  # int duration = json.getInteger("duration"): the null unbox
            raise NullPointerException()
        totalBytes = get_integer(json, "totalBytes")  # noqa: N806
        if totalBytes is None:  # int totalBytes = json.getInteger("totalBytes")
            raise NullPointerException()
        player = get_boolean(json, "player")
        if player is None:  # boolean player = json.getBoolean("player")
            raise NullPointerException()
        sinfo = self.findRtpSession(json)
        if sinfo is not None:
            if player:
                time = sinfo.onPlaytime - 1
                sinfo.onPlaytime = time
                log.info(
                    "[ZLM HOOK] 播放器断开，流量统计事件, %s->%s->%s/%s", mediaServerId, schema, app, streamId
                )
            else:
                log.info(
                    "[ZLM HOOK] 推流器断开，流量统计事件, %s->%s->%s/%s", mediaServerId, schema, app, streamId
                )
                sinfo.pushing = False
                sinfo.player = 0
                sinfo.onPlaytime = 0
            self.videoSessionManager.put(sinfo, None)
        log.info("[ZLM HOOK] onFlowReport：维持时间：%s/上下行流量：%s", duration, totalBytes)
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onRtpServerTimeout(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        stream_id = get_string(json, "stream_id")  # noqa: N806
        ssrc = get_string(json, "ssrc")
        log.warn("[ZLM HOOK] rtpServer收流超时：%s->%s(%s)", mediaServerId, stream_id, ssrc)
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onSendRtpStopped(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        log.warn("[ZLM HOOK] rtp发送停止回调：%s", json)
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        stream_id = get_string(json, "stream_id")  # noqa: N806
        ssrc = get_string(json, "ssrc")
        log.warn("[ZLM HOOK] rtp发送停止回调：%s->%s(%s)", mediaServerId, stream_id, ssrc)
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onRecordMp4(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        mediaServerId = get_string(json, "mediaServerId")  # noqa: N806
        file_path = get_string(json, "file_path")  # noqa: N806
        app = get_string(json, "app")
        stream = get_string(json, "stream")
        log.info("[ZLM HOOK] 录制完成：%s->%s %s (%s)", mediaServerId, app, stream, file_path)
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onServerStarted(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        log.info("[ZLM HOOK] 流媒体服务启动成功 mediaServerId=%s", get_string(json, "mediaServerId"))
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onServerKeepalive(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        log.debug("[ZLM HOOK] 流媒体服务心跳 mediaServerId=%s", get_string(json, "mediaServerId"))
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def onServerExited(self, json: HashMap) -> HashMap:  # noqa: N802, A002
        log.info("[ZLM HOOK] 流媒体服务退出 mediaServerId=%s", get_string(json, "mediaServerId"))
        ret = HashMap()
        ret["code"] = 0
        ret["msg"] = "success"
        return ret

    def updateStream(self, sInfo):  # noqa: N802
        if sInfo is None:
            log.error("updateStream sInfo is null")
            return None
        streamId = sInfo.stream  # noqa: N806
        ssrc = sInfo.ssrc  # noqa: N806
        mediaInfo = self.mediaServerService.selectMediaServerByServerId(sInfo.mediaServerId)
        if mediaInfo is None:
            return None
        streamUrl = Stream()  # new Stream(deviceSipId, channelId, streamId, ssrc)
        streamUrl.deviceID = sInfo.deviceId
        streamUrl.channelId = sInfo.channelId
        streamUrl.streamId = streamId
        streamUrl.ssrc = ssrc
        token = self.mediaAccessTokens.issuePlayback(sInfo)
        server = mediaInfo.ip if _objects_equals(mediaInfo.domain, "") else mediaInfo.domain
        http = "http://%s:%s/rtp/%s" % (
            java_str(mediaInfo.ip),
            java_str(mediaInfo.portHttp),
            java_str(streamId),
        )
        https = "https://%s:%s/rtp/%s" % (
            java_str(mediaInfo.ip),
            java_str(mediaInfo.portHttps),
            java_str(streamId),
        )
        streamUrl.flv = self.mediaAccessTokens.playbackUrl(http + ".live.flv", token)
        streamUrl.https_flv = self.mediaAccessTokens.playbackUrl(
            "https://%s:%s/rtp/%s.live.flv"
            % (java_str(server), java_str(mediaInfo.portHttps), java_str(streamId)),
            token,
        )
        streamUrl.ws_flv = self.mediaAccessTokens.playbackUrl(
            "ws://%s:%s/rtp/%s.live.flv"
            % (java_str(mediaInfo.ip), java_str(mediaInfo.portHttps), java_str(streamId)),
            token,
        )
        streamUrl.rtmp = self.mediaAccessTokens.playbackUrl(
            "rtmp://%s:%s/rtp/%s"
            % (java_str(mediaInfo.ip), java_str(mediaInfo.portRtmp), java_str(streamId)),
            token,
        )
        streamUrl.rtsp = self.mediaAccessTokens.playbackUrl(
            "rtsp://%s:%s/rtp/%s"
            % (java_str(mediaInfo.ip), java_str(mediaInfo.portRtsp), java_str(streamId)),
            token,
        )
        streamUrl.fmp4 = self.mediaAccessTokens.playbackUrl(http + ".live.mp4", token)
        streamUrl.https_fmp4 = self.mediaAccessTokens.playbackUrl(https + ".live.mp4", token)
        streamUrl.hls = self.mediaAccessTokens.playbackUrl(http + "/hls.m3u8", token)
        streamUrl.https_hls = self.mediaAccessTokens.playbackUrl(
            "https://%s:%s/rtp/%s/hls.m3u8"
            % (java_str(mediaInfo.ip), java_str(mediaInfo.portHttp), java_str(streamId)),
            token,
        )

        if _objects_equals(mediaInfo.protocol, "http"):
            streamUrl.playurl = streamUrl.flv
        elif _objects_equals(mediaInfo.protocol, "https"):
            streamUrl.playurl = streamUrl.https_flv
        elif _objects_equals(mediaInfo.protocol, "ws"):
            streamUrl.playurl = streamUrl.ws_flv
        elif _objects_equals(mediaInfo.protocol, "rtmp"):
            streamUrl.playurl = streamUrl.rtmp
        elif _objects_equals(mediaInfo.protocol, "rtsp"):
            streamUrl.playurl = streamUrl.rtsp

        return streamUrl


def _objects_equals(left, right) -> bool:
    return (left == right) if (left is not None and right is not None) else left is right
