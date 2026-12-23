"""com.fastbee.data.controller.protocol.ProtocolController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/protocol/ProtocolController.java):
协议, a CRUD list behind @PreAuthorize with an Excel export."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.protocol import Protocol
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class ProtocolController(BaseController):
    def __init__(self) -> None:
        self.protocolService = container.bean("com.fastbee.iot.service.IProtocolService")

    def list(self, protocol: Protocol) -> TableDataInfo:  # 查询协议列表
        self.startPage()
        rows = self.protocolService.selectProtocolList(protocol)
        return self.getDataTable(rows)

    def export(self, response, protocol: Protocol) -> None:  # 导出协议列表
        rows = self.protocolService.selectProtocolList(protocol)
        ExcelUtil(Protocol).exportExcel(response, rows, "协议数据")

    def getInfo(self, id: int) -> AjaxResult:  # noqa: A002, N802  # 获取协议详细信息
        return AjaxResult.success(self.protocolService.selectProtocolById(id))

    def add(self, protocol: Protocol) -> AjaxResult:  # 新增协议
        return self.toAjax(self.protocolService.insertProtocol(protocol))

    def edit(self, protocol: Protocol) -> AjaxResult:  # 修改协议
        return self.toAjax(self.protocolService.updateProtocol(protocol))

    def remove(self, ids: list) -> AjaxResult:  # 删除协议
        return self.toAjax(self.protocolService.deleteProtocolByIds(ids))
