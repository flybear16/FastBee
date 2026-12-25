"""com.fastbee.sip.server.impl.SipCmdImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/impl/SipCmdImpl.java)."""

from __future__ import annotations

import logging
import time
import traceback

from fastbee.app.sip.enums.session_type import SessionType
from fastbee.app.sip.model.invite_info import InviteInfo
from fastbee.app.sip.model.video_session_info import VideoSessionInfo
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import InvalidArgumentException, ParseException, SipException
from fastbee.app.sip.util.sip_util import SipUtil
from fastbee.web import container
from fastbee.web.text import java_str

log = logging.getLogger("com.fastbee.sip.server.impl.SipCmdImpl")


class SipCmdImpl:
    def __init__(self) -> None:
        self.streamSession = container.bean("com.fastbee.sip.server.VideoSessionManager")  # noqa: N806
        self.headerBuilder = container.bean("com.fastbee.sip.server.ReqMsgHeaderBuilder")  # noqa: N806
        self.sipConfigService = container.bean("com.fastbee.sip.service.ISipConfigService")  # noqa: N806
        self.mediaServerService = container.bean("com.fastbee.sip.service.IMediaServerService")  # noqa: N806
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N806
        self.zlmApiUtils = container.bean("com.fastbee.sip.util.ZlmApiUtils")  # noqa: N806
        self.videoSessionManager = container.bean("com.fastbee.sip.server.VideoSessionManager")  # noqa: N806
        self.inviteService = container.bean("com.fastbee.sip.service.IInviteService")  # noqa: N806
        self.sipserver = sip_layer.udpSipServer()  # @Qualifier("udpSipServer") SipProvider

    def playStreamCmd(self, device, channelId: str, record: bool):  # noqa: N802
        try:
            sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(device.deviceSipId)  # noqa: N806
            if sipConfig is None:
                log.error("playStreamCmd sipConfig is null")
                return None
            mediaInfo = self.mediaServerService.selectMediaServerBydeviceSipId(device.deviceSipId)  # noqa: N806
            if mediaInfo is None:
                log.error("playStreamCmd mediaInfo is null")
                return None
            info = VideoSessionInfo()
            info.mediaServerId = mediaInfo.serverId
            info.deviceId = device.deviceSipId
            info.channelId = channelId
            info.streamMode = device.streamMode.upper()
            if record:
                info.type = SessionType.playrecord
                fromTag = "playrecord"
            else:
                info.type = SessionType.play
                fromTag = "play"
            # 创建rtp服务器
            info = self.mediaServerService.createRTPServer(sipConfig, mediaInfo, device, info)
            # 创建Invite会话
            content = self.buildRequestContent(sipConfig, mediaInfo, info)
            request = self.headerBuilder.createInviteRequest(
                device, sipConfig, channelId, content, info.ssrc, fromTag
            )
            # 发送消息
            transaction = self.transmitRequest(request)
            log.info("playStreamCmd streamSession: %s", info)
            invite = InviteInfo()
            invite.ssrc = info.ssrc
            invite.fromTag = fromTag
            invite.callId = transaction.dialog.getCallId().getCallId()
            invite.port = info.port
            log.warn("playStreamCmd invite: %s", invite)
            self.inviteService.updateInviteInfo(info, invite)
            info.playRequestedAt = int(time.time() * 1000)  # System.currentTimeMillis()
            self.streamSession.put(info, transaction)
            return info
        except (SipException, ParseException, InvalidArgumentException):
            traceback.print_exc()
        return None

    def streamByeCmd(self, device, channelId: str, stream: str, ssrc: str | None) -> None:  # noqa: N802
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(device.deviceSipId)  # noqa: N806
        if sipConfig is None:
            log.error("[发送BYE] sipConfig is null")
            return
        SessionInfoList = self.streamSession.getSessionInfoForAll(  # noqa: N806
            device.deviceSipId, channelId, stream, ssrc
        )
        if SessionInfoList is None or len(SessionInfoList) == 0:
            log.warn("[发送BYE] 未找到事务信息,设备： device: %s, channel: %s", device.deviceSipId, channelId)
            return
        for info in SessionInfoList:
            mediaInfo = self.mediaServerService.selectMediaServerByServerId(info.mediaServerId)
            if mediaInfo is None:
                log.error("[发送BYE] mediaInfo is null")
                continue
            try:
                log.warn(
                    "[发送BYE] 设备： device: %s, channel: %s, stream: %s, ssrc: %s",
                    device.deviceSipId,
                    info.channelId,
                    info.stream,
                    info.ssrc,
                )
                list_ = self.inviteService.getInviteInfoAll(
                    info.type, info.deviceId, info.channelId, info.stream
                )
                if not list_:
                    log.warn("[发送BYE] 未找到invite信息,设备： Stream: %s", info.stream)
                else:
                    for invite in list_:
                        # 发送bye消息
                        request = self.headerBuilder.createByeRequest(device, sipConfig, channelId, invite)
                        # 获取缓存会话
                        transaction = self.videoSessionManager.getclientTransaction(info)
                        if transaction is None:
                            log.warn("[发送BYE] transaction is null")
                            continue
                        dialog = transaction.dialog
                        if dialog is None:
                            log.warn("[发送BYE] transaction is dialog")
                            continue
                        # 创建客户端，发送请求
                        clientTransaction = self.sipserver.getNewClientTransaction(request)  # noqa: N806
                        dialog.sendRequest(clientTransaction)
                        # 释放ssrc
                        SipUtil.releaseSsrc(info.ssrc)
                        # 关闭rtp服务器
                        self.zlmApiUtils.closeRTPServer(mediaInfo, stream)
                        log.warn("closeRTPServer Port:%s", info.port)
                        if info.pushing:
                            info.pushing = False
                        if info.recording:
                            info.pushing = False  # the Java method sets pushing here, not recording
                        self.streamSession.put(info, None)
                        # 删除会话缓存
                        self.streamSession.remove(info.deviceId, info.channelId, stream, info.ssrc)
                        # 删除invite缓存
                        self.inviteService.removeInviteInfo(
                            info.type, info.deviceId, info.channelId, info.stream
                        )
            except (ParseException, SipException, InvalidArgumentException):
                traceback.print_exc()

    def streamByeCmdByDeviceId(  # noqa: N802
        self, deviceId: str, channelId: str, stream: str, ssrc: str | None
    ) -> None:
        """streamByeCmd(String deviceId, String channelId, String stream, String ssrc), the
        overload that looks the device up first."""
        dev = self.sipDeviceService.selectSipDeviceBySipId(deviceId)
        if dev is None:
            log.error("[发送BYE] device is null")
            return
        self.streamByeCmd(dev, channelId, stream, ssrc)

    def transmitRequest(self, request):  # noqa: N802
        log.info("transmitRequest:%s", request)
        clientTransaction = self.sipserver.getNewClientTransaction(request)  # noqa: N806
        clientTransaction.sendRequest()
        return clientTransaction

    def buildRequestContent(  # noqa: N802
        self,
        sipConfig,
        mediaInfo,
        info: VideoSessionInfo,  # noqa: N803
    ) -> str:
        streamMode = info.streamMode  # noqa: N806
        content = []
        content.append("v=0\r\n")
        if java_str(info.type) == "play":
            content.append("o=" + java_str(info.channelId) + " 0 0 IN IP4 " + java_str(mediaInfo.ip) + "\r\n")
            content.append("s=Play\r\n")
            content.append("c=IN IP4 " + java_str(mediaInfo.ip) + "\r\n")
            content.append("t=0 0\r\n")
        if sipConfig.seniorsdp is not None and sipConfig.seniorsdp == 1:
            if streamMode == "TCP-PASSIVE":
                content.append("m=video " + java_str(info.port) + " TCP/RTP/AVP 96 126 125 99 34 98 97\r\n")
            elif streamMode == "TCP-ACTIVE":
                content.append("m=video " + java_str(info.port) + " TCP/RTP/AVP 96 126 125 99 34 98 97\r\n")
            elif streamMode == "UDP":
                content.append("m=video " + java_str(info.port) + " RTP/AVP 96 126 125 99 34 98 97\r\n")
            content.append("a=recvonly\r\n")
            content.append("a=rtpmap:96 PS/90000\r\n")
            content.append("a=fmtp:126 profile-level-id=42e01e\r\n")
            content.append("a=rtpmap:126 H264/90000\r\n")
            content.append("a=rtpmap:125 H264S/90000\r\n")
            content.append("a=fmtp:125 profile-level-id=42e01e\r\n")
            content.append("a=rtpmap:99 MP4V-ES/90000\r\n")
            content.append("a=fmtp:99 profile-level-id=3\r\n")
            content.append("a=rtpmap:98 H264/90000\r\n")
            content.append("a=rtpmap:97 MPEG4/90000\r\n")
            if streamMode == "TCP-PASSIVE":  # tcp被动模式
                content.append("a=setup:passive\r\n")
                content.append("a=connection:new\r\n")
            elif streamMode == "TCP-ACTIVE":  # tcp主动模式
                content.append("a=setup:active\r\n")
                content.append("a=connection:new\r\n")
        else:
            if streamMode == "TCP-PASSIVE":
                content.append("m=video " + java_str(info.port) + " TCP/RTP/AVP 96 97 98 99\r\n")
            elif streamMode == "TCP-ACTIVE":
                content.append("m=video " + java_str(info.port) + " TCP/RTP/AVP 96 97 98 99\r\n")
            elif streamMode == "UDP":
                content.append("m=video " + java_str(info.port) + " RTP/AVP 96 97 98\r\n")
            content.append("a=recvonly\r\n")
            content.append("a=rtpmap:96 PS/90000\r\n")
            content.append("a=rtpmap:97 MPEG4/90000\r\n")
            content.append("a=rtpmap:98 H264/90000\r\n")
            if streamMode == "TCP-PASSIVE":  # tcp被动模式
                content.append("a=setup:passive\r\n")
                content.append("a=connection:new\r\n")
            elif streamMode == "TCP-ACTIVE":  # tcp主动模式
                content.append("a=setup:active\r\n")
                content.append("a=connection:new\r\n")
        if info.type == SessionType.download:
            content.append("a=downloadspeed:" + java_str(info.downloadSpeed) + "\r\n")
        content.append("y=" + java_str(info.ssrc) + "\r\n")  # ssrc
        return "".join(content)
