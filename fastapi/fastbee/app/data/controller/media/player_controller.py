"""com.fastbee.data.controller.media.PlayerController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/PlayerController.java):
播放器."""

from __future__ import annotations

import logging

from fastbee.app.common.utils import security_utils
from fastbee.app.sip.domain.sip_device_channel import SipDeviceChannel
from fastbee.web import container
from fastbee.web.errors import AccessDenied  # org.springframework.security.access
from fastbee.web.jackson import AjaxResult

log = logging.getLogger("fastbee.PlayerController")


class PlayerController:
    def __init__(self) -> None:
        self.playService = container.bean("com.fastbee.sip.service.IPlayService")  # @Autowired  # noqa: N806
        self.channelMapper = container.bean(  # @Autowired  # noqa: N806
            "com.fastbee.sip.mapper.SipDeviceChannelMapper"
        )

    def getBigScreenUrl(self, deviceId: str, channelId: str) -> AjaxResult:  # noqa: N802
        self.requireChannelAccess(deviceId, channelId)
        stream = self.playService.play(deviceId, channelId, False)
        return (
            AjaxResult.error("视频流暂不可用")
            if stream is None or stream.https_fmp4 is None
            else AjaxResult.success("success!", stream.https_fmp4)
        )

    def play(self, deviceId: str, channelId: str) -> AjaxResult:  # 直播播放
        self.requireChannelAccess(deviceId, channelId)
        stream = self.playService.play(deviceId, channelId, False)
        return (
            AjaxResult.error("视频流暂不可用") if stream is None else AjaxResult.success("success!", stream)
        )

    def closeStream(self, deviceId: str, channelId: str, streamId: str) -> AjaxResult:  # noqa: N802  # 停止推流
        self.requireChannelAccess(deviceId, channelId)
        return AjaxResult.success("success!", self.playService.closeStream(deviceId, channelId, streamId))

    def requireChannelAccess(self, deviceId: str, channelId: str) -> None:  # noqa: N802
        userId = security_utils.getUserId()
        administrator = security_utils.isAdmin(userId)
        query = SipDeviceChannel()
        query.deviceSipId = deviceId
        query.channelSipId = channelId
        if not administrator:
            query.tenantId = userId
        allowed = any(
            _objects_equals(deviceId, channel.deviceSipId)
            and _objects_equals(channelId, channel.channelSipId)
            and (administrator or _objects_equals(userId, channel.tenantId))
            for channel in self.channelMapper.selectSipDeviceChannelList(query)
        )
        if not allowed:
            log.warn("拒绝访问视频通道 userId=%s, deviceId=%s, channelId=%s", userId, deviceId, channelId)
            raise AccessDenied("无权访问该视频通道")


def _objects_equals(left, right) -> bool:
    return (left == right) if (left is not None and right is not None) else left is right
