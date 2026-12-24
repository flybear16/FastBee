"""com.fastbee.data.controller.media.MediaServerController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/MediaServerController.java):
流媒体服务器配置Controller."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.sip.domain.media_server import MediaServer
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class MediaServerController(BaseController):
    def __init__(self) -> None:
        self.mediaServerService = container.bean("com.fastbee.sip.service.IMediaServerService")

    def list(self, mediaServer: MediaServer) -> TableDataInfo:  # 查询流媒体服务器配置列表
        self.startPage()
        return self.getDataTable(self.mediaServerService.selectMediaServerList(mediaServer))

    def export(self, response, mediaServer: MediaServer) -> None:  # 导出流媒体服务器配置列表
        lst = self.mediaServerService.selectMediaServerList(mediaServer)
        ExcelUtil(MediaServer).exportExcel(response, lst, "流媒体服务器配置数据")

    def getInfo(self) -> AjaxResult:  # 获取流媒体服务器配置详细信息,只获取第一条
        lst = self.mediaServerService.selectMediaServer()
        if lst is None or len(lst) == 0:
            mediaServer = MediaServer()
            # 设置默认值
            mediaServer.enabled = 1
            mediaServer.domain = ""
            mediaServer.ip = ""
            mediaServer.portHttp = 8082
            mediaServer.portHttps = 8443
            mediaServer.portRtmp = 1935
            mediaServer.portRtsp = 554
            mediaServer.protocol = "HTTP"
            mediaServer.secret = "035c73f7-bb6b-4889-a715-d9eb2d192xxx"
            mediaServer.rtpPortRange = "30000,30500"
            lst = []
            lst.append(mediaServer)
        return AjaxResult.success(lst[0])

    def add(self, mediaServer: MediaServer) -> AjaxResult:  # 新增流媒体服务器配置
        return self.toAjax(self.mediaServerService.insertMediaServer(mediaServer))

    def edit(self, mediaServer: MediaServer) -> AjaxResult:  # 修改流媒体服务器配置
        return self.toAjax(self.mediaServerService.updateMediaServer(mediaServer))

    def remove(self, ids: list) -> AjaxResult:  # 删除流媒体服务器配置
        return self.toAjax(self.mediaServerService.deleteMediaServerByIds(ids))

    def getMediaList(self, schema: str, stream: str) -> AjaxResult:  # noqa: N802  # 获取流媒体服务器视频流信息列表
        return AjaxResult.success("success!", self.mediaServerService.getMediaList(schema, stream))

    def listRtpServer(self) -> AjaxResult:  # noqa: N802  # 获取rtp推流端口列表
        return AjaxResult.success("success!", self.mediaServerService.listRtpServer())

    def checkMediaServer(self, ip: str, port: int, secret: str) -> AjaxResult:  # noqa: N802  # 检验流媒体服务
        return AjaxResult.success("success!", self.mediaServerService.checkMediaServer(ip, port, secret))
