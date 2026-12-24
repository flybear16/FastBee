"""com.fastbee.data.controller.media.SipDeviceController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/SipDeviceController.java):
监控设备Controller."""

from __future__ import annotations

import os

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.file.file_upload_utils import getDefaultBaseDir
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.sip.domain.sip_device import SipDevice
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo
from fastbee.web.text import java_str

IMAGE_PNG = "image/png"  # org.springframework.http.MediaType.IMAGE_PNG_VALUE


class SipDeviceController(BaseController):
    def __init__(self) -> None:
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")

    def list(self, sipDevice: SipDevice) -> TableDataInfo:  # 查询监控设备列表
        self.startPage()
        return self.getDataTable(self.sipDeviceService.selectSipDeviceList(sipDevice))

    def listchannel(self, deviceId: str) -> AjaxResult:  # 查询监控设备树结构
        return AjaxResult.success(self.sipDeviceService.selectSipDeviceChannelList(deviceId))

    def export(self, response, sipDevice: SipDevice) -> None:  # 导出监控设备列表
        lst = self.sipDeviceService.selectSipDeviceList(sipDevice)
        ExcelUtil(SipDevice).exportExcel(response, lst, "监控设备数据")

    def getInfo(self, deviceId: str) -> AjaxResult:  # noqa: N802  # 获取监控设备详细信息
        return AjaxResult.success(self.sipDeviceService.selectSipDeviceBySipId(deviceId))

    def add(self, sipDevice: SipDevice) -> AjaxResult:  # 新增监控设备
        return self.toAjax(self.sipDeviceService.insertSipDevice(sipDevice))

    def edit(self, sipDevice: SipDevice) -> AjaxResult:  # 修改监控设备
        return self.toAjax(self.sipDeviceService.updateSipDevice(sipDevice))

    def remove(self, *arguments) -> AjaxResult:
        """Java's two overloads: remove(@PathVariable Long[] deviceIds) and
        remove(@PathVariable String sipId), one argument each."""
        argument = arguments[0]
        if isinstance(argument, list):  # Long[] deviceIds
            return self.toAjax(self.sipDeviceService.deleteSipDeviceByDeviceIds(argument))
        return self.toAjax(self.sipDeviceService.deleteSipDeviceBySipId(argument))

    def getSnap(self, resp, deviceId: str, channelId: str) -> None:  # noqa: N802  # 根据设备id捕捉
        path = os.path.join(
            java_str(getDefaultBaseDir()),
            "snap",
            deviceId + "_" + channelId + ".jpg",
        )
        try:
            with open(path, "rb") as stream:
                resp.setContentType(IMAGE_PNG)
                resp.getOutputStream().write(stream.read())
        except OSError:
            resp.setStatus(404)  # HttpServletResponse.SC_NOT_FOUND
