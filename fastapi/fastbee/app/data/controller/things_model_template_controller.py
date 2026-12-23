"""com.fastbee.data.controller.ThingsModelTemplateController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ThingsModelTemplateController.java):
通用物模型, a CRUD list behind @PreAuthorize, an Excel export and import, and the points of a template."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.things_model_template import ThingsModelTemplate
from fastbee.app.iot.domain.var_temp import VarTemp
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class ThingsModelTemplateController(BaseController):
    def __init__(self) -> None:
        self.thingsModelTemplateService = container.bean(
            "com.fastbee.iot.service.IThingsModelTemplateService"
        )

    def list(self, thingsModelTemplate: ThingsModelTemplate) -> TableDataInfo:  # 查询通用物模型列表
        self.startPage()
        return self.getDataTable(
            self.thingsModelTemplateService.selectThingsModelTemplateList(thingsModelTemplate)
        )

    def export(self, response, thingsModelTemplate: ThingsModelTemplate) -> None:  # 导出通用物模型列表
        rows = self.thingsModelTemplateService.selectThingsModelTemplateList(thingsModelTemplate)
        ExcelUtil(ThingsModelTemplate).exportExcel(response, rows, "通用物模型数据")

    def getInfo(self, templateId: int) -> AjaxResult:  # noqa: N802  # 获取通用物模型详细信息
        return AjaxResult.success(
            self.thingsModelTemplateService.selectThingsModelTemplateByTemplateId(templateId)
        )

    def add(self, thingsModelTemplate: ThingsModelTemplate) -> AjaxResult:  # 新增通用物模型
        return self.toAjax(self.thingsModelTemplateService.insertThingsModelTemplate(thingsModelTemplate))

    def edit(self, thingsModelTemplate: ThingsModelTemplate) -> AjaxResult:  # 修改通用物模型
        return self.toAjax(self.thingsModelTemplateService.updateThingsModelTemplate(thingsModelTemplate))

    def remove(self, templateIds: list) -> AjaxResult:  # 删除通用物模型
        return self.toAjax(
            self.thingsModelTemplateService.deleteThingsModelTemplateByTemplateIds(templateIds)
        )

    def temp(self, response) -> None:  # 物模型导入模板
        ExcelUtil(ThingsModelTemplate).importTemplateExcel(response, "采集点")

    def importData(self, file, tempSlaveId: str | None) -> AjaxResult:  # 导入采集点
        excelUtil = ExcelUtil(ThingsModelTemplate)
        list_ = excelUtil.importExcel(file.getInputStream())
        result = self.thingsModelTemplateService.importData(list_, tempSlaveId)
        return AjaxResult.success(result)

    def getPoints(self, varTemp: VarTemp) -> TableDataInfo:  # noqa: N802  # 根据模板id查询采集点数据
        self.startPage()
        result = self.thingsModelTemplateService.selectAllByTemplateId(varTemp.templateId)
        return self.getDataTable(result)
