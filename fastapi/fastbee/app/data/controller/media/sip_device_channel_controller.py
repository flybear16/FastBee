"""com.fastbee.data.controller.media.SipDeviceChannelController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/SipDeviceChannelController.java):
监控设备通道信息Controller."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.sip.domain.sip_device_channel import SipDeviceChannel
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SipDeviceChannelController(BaseController):
    def __init__(self) -> None:
        self.sipDeviceChannelService = container.bean("com.fastbee.sip.service.ISipDeviceChannelService")

    def list(self, sipDeviceChannel: SipDeviceChannel) -> TableDataInfo:  # 查询监控设备通道信息列表
        self.startPage()
        return self.getDataTable(self.sipDeviceChannelService.selectSipDeviceChannelList(sipDeviceChannel))

    def export(self, response, sipDeviceChannel: SipDeviceChannel) -> None:  # 导出监控设备通道信息列表
        lst = self.sipDeviceChannelService.selectSipDeviceChannelList(sipDeviceChannel)
        ExcelUtil(SipDeviceChannel).exportExcel(response, lst, "监控设备通道信息数据")

    def getInfo(self, channelId: int) -> AjaxResult:  # noqa: N802  # 获取监控设备通道信息详细信息
        return AjaxResult.success(self.sipDeviceChannelService.selectSipDeviceChannelByChannelId(channelId))

    def add(self, createNum: int, sipDeviceChannel: SipDeviceChannel) -> AjaxResult:  # 新增监控设备通道信息
        return AjaxResult.success(
            "操作成功", self.sipDeviceChannelService.insertSipDeviceChannelGen(createNum, sipDeviceChannel)
        )

    def edit(self, sipDeviceChannel: SipDeviceChannel) -> AjaxResult:  # 修改监控设备通道信息
        return self.toAjax(self.sipDeviceChannelService.updateSipDeviceChannel(sipDeviceChannel))

    def remove(self, channelIds: list) -> AjaxResult:  # 删除监控设备通道信息
        return self.toAjax(self.sipDeviceChannelService.deleteSipDeviceChannelByChannelIds(channelIds))
