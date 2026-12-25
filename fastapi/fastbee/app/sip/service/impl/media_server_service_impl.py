"""com.fastbee.sip.service.impl.MediaServerServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/MediaServerServiceImpl.java):
流媒体服务器配置Service业务层处理."""

from __future__ import annotations

import logging
import random
import uuid
from typing import Any

from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.sip.domain.media_server import MediaServer
from fastbee.app.sip.domain.sip_config import SipConfig
from fastbee.app.sip.domain.sip_device import SipDevice
from fastbee.app.sip.enums.session_type import SessionType
from fastbee.app.sip.model.video_session_info import VideoSessionInfo
from fastbee.fastjson import get_integer
from fastbee.web import container
from fastbee.web.errors import AccessDenied, JavaError, NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.text import java_str

log = logging.getLogger("com.fastbee.sip.service.impl.MediaServerServiceImpl")


class MediaServerServiceImpl:
    def __init__(self) -> None:
        self.mediaServerMapper = container.bean("com.fastbee.sip.mapper.MediaServerMapper")
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")
        self.zlmApiUtils = container.bean("com.fastbee.sip.util.ZlmApiUtils")
        self.streamSession = container.bean("com.fastbee.sip.server.VideoSessionManager")
        self.mediaAccessTokens = container.bean("com.fastbee.sip.service.MediaAccessTokens")
        self.sipConfig = container.bean("com.fastbee.sip.conf.SysSipConfig")

    def selectMediaServerById(self, id: int | None) -> MediaServer | None:  # noqa: A002, N802
        return self.mediaServerMapper.selectMediaServerById(id)

    def selectMediaServerByServerId(self, serverId: str | None) -> MediaServer | None:  # noqa: N802
        if serverId is None or serverId == "":
            return None
        query = MediaServer()
        query.serverId = serverId
        nodes = self.mediaServerMapper.selectMediaServerList(query)
        return nodes[0] if len(nodes) == 1 and serverId == nodes[0].serverId else None

    def selectMediaServer(self) -> list:  # noqa: N802
        mediaServer = MediaServer()
        user = security_utils.getLoginUser().user
        if not user.admin:
            mediaServer.tenantId = user.userId
        return self.mediaServerMapper.selectMediaServer(mediaServer)

    def selectMediaServerBytenantId(self, tenantId: int | None) -> MediaServer | None:  # noqa: N802
        lst = self.mediaServerMapper.selectMediaServerBytenantId(tenantId)
        if len(lst) == 0:
            return None if tenantId == 1 else self.selectMediaServerBytenantId(1)
        if len(lst) == 1:
            return lst[0]
        # 随机选择一个流媒体节点
        index = random.randrange(len(lst))
        return lst[index]

    def selectMediaServerBydeviceSipId(self, deviceSipId: str) -> MediaServer | None:  # noqa: N802
        device = self.deviceMapper.selectDeviceBySerialNumber(deviceSipId)
        if device is not None:
            lst = self.mediaServerMapper.selectMediaServerBytenantId(device.tenantId)
            if len(lst) == 0:
                return self.selectMediaServerBytenantId(1)
            if len(lst) == 1:
                return lst[0]
            # 随机选择一个流媒体节点
            index = random.randrange(len(lst))
            return lst[index]
        return self.selectMediaServerBytenantId(1)

    def selectMediaServerList(self, mediaServer: MediaServer) -> list:  # noqa: N802
        user = security_utils.getLoginUser().user
        mediaServer.tenantId = user.userId
        return self.mediaServerMapper.selectMediaServerList(mediaServer)

    def insertMediaServer(self, mediaServer: MediaServer) -> int:  # noqa: N802
        # 判断是否为管理员
        mediaServer.isSys = 1
        user = security_utils.getLoginUser().user
        if user.deptId is None:
            raise ServiceException(message("only.allow.tenant.config"))
        if not security_utils.isAdmin(user.userId):
            mediaServer.isSys = 0
        mediaServer.tenantId = user.userId
        mediaServer.tenantName = user.userName
        # 判断相同ip服务器是否存在
        temp = MediaServer()
        temp.ip = mediaServer.ip
        lst = self.mediaServerMapper.selectMediaServerList(temp)
        if len(lst) > 0:
            return 0
        mediaServer.createTime = date_utils.getNowDate()
        ret = self.syncMediaServer(mediaServer, mediaServer.secret)
        if ret:
            return self.mediaServerMapper.insertMediaServer(mediaServer)
        return 0

    def updateMediaServer(self, mediaServer: MediaServer) -> int:  # noqa: N802
        if mediaServer.id is not None:
            current = self.requireMediaServerAccess(mediaServer.id)
            newSecret = mediaServer.secret
            mediaServer.tenantId = current.tenantId
            mediaServer.tenantName = current.tenantName
            mediaServer.secret = current.secret
            ret = self.syncMediaServer(mediaServer, newSecret)
            if ret:
                mediaServer.secret = newSecret
                mediaServer.updateTime = date_utils.getNowDate()
                return self.mediaServerMapper.updateMediaServer(mediaServer)
        return 0

    def syncMediaServer(self, mediaServer: MediaServer, secret: str) -> bool:  # noqa: N802
        self.requireUniqueServerId(mediaServer)
        param: dict[str, Any] = self.mediaHookConfig(mediaServer)
        param["api.secret"] = secret
        param["general.flowThreshold"] = "64"
        param["hook.on_record_ts"] = ""
        param["hook.on_shell_login"] = ""
        param["hook.timeoutSec"] = "20"
        param["hook.alive_interval"] = "60.0"

        param["rtsp.port"] = _long_to_string(mediaServer.portRtsp)  # getPortRtsp().toString()
        param["rtmp.port"] = _long_to_string(mediaServer.portRtmp)

        param["record.appName"] = "record"
        param["record.filePath"] = "./record"
        if not _object_is_empty(mediaServer.rtpPortRange):
            param["rtp_proxy.port_range"] = mediaServer.rtpPortRange.replace(",", "-")
            log.warning("[ZLM] 修改RTP推流端口时，请同步Docker端口映射")
        responseJSON = self.zlmApiUtils.setServerConfig(mediaServer, param)
        if responseJSON is not None and get_integer(responseJSON, "code") == 0:
            log.info("[ZLM] 设置成功,开始重启以保证配置生效")
            restartTarget = MediaServer()
            restartTarget.ip = mediaServer.ip
            restartTarget.portHttp = mediaServer.portHttp
            restartTarget.secret = secret
            self.zlmApiUtils.restartServer(restartTarget)
            return True
        log.warning("[ZLM] 设置失败 mediaServerId=%s", java_str(mediaServer.serverId))
        return False

    def syncMediaHookSecurity(self) -> None:  # noqa: N802
        """@EventListener(ApplicationReadyEvent.class): the candidate's startup wiring does not
        raise it before the first request touches this bean, as the container builds lazily."""
        if not self.sipConfig.enabled:
            return
        for node in self.mediaServerMapper.selectMediaServerList(MediaServer()):
            try:
                self.requireUniqueServerId(node)
                result = self.zlmApiUtils.setServerConfig(node, self.mediaHookConfig(node))
                if result is not None and get_integer(result, "code") == 0:
                    log.info("[ZLM] 回调配置同步成功 mediaServerId=%s", java_str(node.serverId))
                    continue
            except (ServiceException, JavaError, AccessDenied) as e:  # catch (RuntimeException e)
                log.warning(
                    "[ZLM] 回调配置同步异常 mediaServerId=%s, error=%s",
                    java_str(node.serverId),
                    type(e).__name__,
                )
                continue
            log.warning(
                "[ZLM] 回调配置同步失败，请检查节点并重新保存流媒体配置 mediaServerId=%s",
                java_str(node.serverId),
            )

    def mediaHookConfig(self, mediaServer: MediaServer) -> dict:  # noqa: N802
        from fastbee.web.jackson import HashMap

        hookPrex = "http://%s/zlmhook" % java_str(mediaServer.hookurl)  # noqa: N806
        param = HashMap()
        token = self.mediaAccessTokens.provisionHookToken(mediaServer)
        hookQuery = "?hookToken=" + token

        param["hook.enable"] = "1"
        # Older ZLM versions support an admin query string that skips playback hooks.
        param["hook.admin_params"] = "fastbeeInternal=" + uuid.uuid4().hex
        param["api.apiDebug"] = "0"
        param["general.mediaServerId"] = mediaServer.serverId
        for event in (
            "on_play",
            "on_http_access",
            "on_publish",
            "on_server_started",
            "on_stream_changed",
            "on_stream_none_reader",
            "on_stream_not_found",
            "on_send_rtp_stopped",
            "on_rtp_server_timeout",
            "on_flow_report",
            "on_server_keepalive",
            "on_server_exited",
        ):
            param["hook." + event] = hookPrex + "/" + event + hookQuery
        if mediaServer.protocol == "http":
            param["hook.on_record_mp4"] = "http://127.0.0.1:%s/zlmhook/on_record_mp4%s" % (
                java_str(mediaServer.recordPort),
                hookQuery,
            )
        elif mediaServer.protocol == "https":
            param["hook.on_record_mp4"] = "https://%s:%s/zlmhook/on_record_mp4%s" % (
                java_str(mediaServer.domain),
                java_str(mediaServer.recordPort),
                hookQuery,
            )
        param["hook.on_rtsp_auth"] = ""
        param["hook.on_rtsp_realm"] = ""

        return param

    def requireUniqueServerId(self, node: MediaServer) -> None:  # noqa: N802
        if node.serverId is None or node.serverId.strip() == "" or len(node.serverId) > 128:
            raise ServiceException("流媒体服务器编号无效")
        query = MediaServer()
        query.serverId = node.serverId
        duplicate = any(
            not _objects_equals(existing.id, node.id)
            for existing in (self.mediaServerMapper.selectMediaServerList(query))
        )
        if duplicate:
            raise ServiceException("流媒体服务器编号重复")

    def deleteMediaServerByIds(self, ids: list) -> int:  # noqa: N802
        for id in ids:  # noqa: A001
            self.requireMediaServerAccess(id)
        return self.mediaServerMapper.deleteMediaServerByIds(ids)

    def deleteMediaServerById(self, id: int) -> int:  # noqa: A002, N802
        self.requireMediaServerAccess(id)
        return self.mediaServerMapper.deleteMediaServerById(id)

    def requireMediaServerAccess(self, id: int) -> MediaServer:  # noqa: N802
        user = security_utils.getLoginUser().user
        node = self.mediaServerMapper.selectMediaServerById(id)
        if node is None or (not user.admin and not _objects_equals(user.userId, node.tenantId)):
            raise AccessDenied("无权管理该流媒体服务器")
        return node

    def getMediaList(self, schema: str, stream: str) -> Any:  # noqa: N802
        user = security_utils.getLoginUser().user
        media = self.selectMediaServerBytenantId(user.userId)
        if media is not None:
            response = self.zlmApiUtils.getMediaList(media, "live", schema, stream)
            if response is None:  # .getJSONObject("data") on the null the API returned
                raise NullPointerException()
            return response.get("data")
        return None

    def listRtpServer(self) -> Any:  # noqa: N802
        user = security_utils.getLoginUser().user
        media = self.selectMediaServerBytenantId(user.userId)
        if media is not None:
            response = self.zlmApiUtils.listRtpServer(media)
            if response is None:  # .getJSONObject("data") on the null the API returned
                raise NullPointerException()
            return response.get("data")
        return None

    def createRTPServer(  # noqa: N802
        self,
        sipConfig: SipConfig,  # noqa: N803
        mediaInfo: MediaServer,  # noqa: N803
        device: SipDevice,
        videoSessionInfo: VideoSessionInfo,  # noqa: N803
    ) -> VideoSessionInfo:
        type_ = videoSessionInfo.type
        if type_ == SessionType.play:
            videoSessionInfo.ssrc = self.streamSession.createPlaySsrc(sipConfig.domain)
            videoSessionInfo.stream = "gb_play_%s_%s" % (
                java_str(device.deviceSipId),
                java_str(videoSessionInfo.channelId),
            )
        elif type_ == SessionType.playrecord:
            videoSessionInfo.ssrc = self.streamSession.createPlaySsrc(sipConfig.domain)
            videoSessionInfo.stream = "gb_playrecord_%s_%s" % (
                java_str(device.deviceSipId),
                java_str(videoSessionInfo.channelId),
            )
        elif type_ == SessionType.playback:
            videoSessionInfo.ssrc = self.streamSession.createPlayBackSsrc(sipConfig.domain)
            videoSessionInfo.stream = java_str(videoSessionInfo.ssrc)
        elif type_ == SessionType.download:
            videoSessionInfo.ssrc = self.streamSession.createPlayBackSsrc(sipConfig.domain)
            videoSessionInfo.stream = java_str(videoSessionInfo.ssrc)

        mediaPort = self.zlmApiUtils.createRTPServer(
            mediaInfo, videoSessionInfo.stream, videoSessionInfo.ssrc, False, False, 0
        )
        videoSessionInfo.port = mediaPort
        return videoSessionInfo

    def checkMediaServer(self, ip: str, port: int | None, secret: str) -> MediaServer | None:  # noqa: N802, A002
        mediaServerItem = MediaServer()
        mediaServerItem.ip = ip
        mediaServerItem.portHttp = port
        mediaServerItem.secret = secret
        zlmServerConfig = self.zlmApiUtils.getMediaServerConfig(mediaServerItem)
        if zlmServerConfig is None:
            return None
        mediaServerItem.serverId = zlmServerConfig.mediaServerId
        mediaServerItem.portRtmp = _long_value(zlmServerConfig.rtmpPort)
        mediaServerItem.portRtsp = _long_value(zlmServerConfig.rtspPort)
        mediaServerItem.rtpProxyPort = _long_value(zlmServerConfig.rtpProxyPort)
        mediaServerItem.hookurl = "java:8080"
        return mediaServerItem


def _object_is_empty(value: Any) -> bool:
    """Spring's ObjectUtils.isEmpty for a String."""
    return value is None or (isinstance(value, str) and value == "")


def _long_to_string(value: int | None) -> str:
    """Long.toString() on the field: a null Long is the NullPointerException it is in Java."""
    if value is None:
        raise NullPointerException()
    return java_str(value)


def _objects_equals(left: Any, right: Any) -> bool:
    return (left == right) if (left is not None and right is not None) else left is right


def _long_value(text: str | None) -> int:
    """Long.valueOf(String)."""
    from fastbee.web.text import java_parse_long

    try:
        return java_parse_long(text)
    except ValueError as e:
        from fastbee.fastjson import NumberFormatException

        raise NumberFormatException(java_str(e)) from None
