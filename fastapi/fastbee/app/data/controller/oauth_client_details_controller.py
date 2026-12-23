"""com.fastbee.data.controller.OauthClientDetailsController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/OauthClientDetailsController.java):
云云对接, a CRUD list behind @PreAuthorize with an Excel export."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.oauth_client_details import OauthClientDetails
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class OauthClientDetailsController(BaseController):
    def __init__(self) -> None:
        self.oauthClientDetailsService = container.bean("com.fastbee.iot.service.IOauthClientDetailsService")

    def list(self, oauthClientDetails: OauthClientDetails) -> TableDataInfo:  # 查询云云对接列表
        self.startPage()
        rows = self.oauthClientDetailsService.selectOauthClientDetailsList(oauthClientDetails)
        return self.getDataTable(rows)

    def export(self, response, oauthClientDetails: OauthClientDetails) -> None:  # 导出云云对接列表
        rows = self.oauthClientDetailsService.selectOauthClientDetailsList(oauthClientDetails)
        ExcelUtil(OauthClientDetails).exportExcel(response, rows, "云云对接数据")

    def getInfo(self, clientId: str) -> AjaxResult:  # noqa: N802  # 获取云云对接详细信息
        return AjaxResult.success(self.oauthClientDetailsService.selectOauthClientDetailsByClientId(clientId))

    def add(self, oauthClientDetails: OauthClientDetails) -> AjaxResult:  # 新增云云对接
        return self.toAjax(self.oauthClientDetailsService.insertOauthClientDetails(oauthClientDetails))

    def edit(self, oauthClientDetails: OauthClientDetails) -> AjaxResult:  # 修改云云对接
        return self.toAjax(self.oauthClientDetailsService.updateOauthClientDetails(oauthClientDetails))

    def remove(self, clientIds: list) -> AjaxResult:  # 删除云云对接
        return self.toAjax(self.oauthClientDetailsService.deleteOauthClientDetailsByClientIds(clientIds))
