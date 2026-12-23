"""com.fastbee.data.controller.ThingsModelController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ThingsModelController.java):
物模型, the thing models of a product: a CRUD list behind @PreAuthorize, the import of a
template's models or of a spreadsheet, and the product's cached JSON document."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.things_model import ThingsModel
from fastbee.app.iot.model.import_things_model_input import ImportThingsModelInput
from fastbee.app.iot.model.varTemp.sync_model import SyncModel
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class ThingsModelController(BaseController):
    def __init__(self) -> None:
        self.thingsModelService = container.bean("com.fastbee.iot.service.IThingsModelService")

    def list(self, thingsModel: ThingsModel) -> TableDataInfo:  # 查询物模型列表
        self.startPage()
        rows = self.thingsModelService.selectThingsModelList(thingsModel)
        return self.getDataTable(rows)

    def permList(self, productId: int) -> AjaxResult:  # noqa: N802  # 查询物模型对应设备分享权限
        rows = self.thingsModelService.selectThingsModelPermList(productId)
        return AjaxResult.success(rows)

    def getInfo(self, modelId: int) -> AjaxResult:  # noqa: N802  # 获取物模型详细信息
        return AjaxResult.success(self.thingsModelService.selectThingsModelByModelId(modelId))

    def add(self, thingsModel: ThingsModel) -> AjaxResult:  # 新增物模型
        result = self.thingsModelService.insertThingsModel(thingsModel)
        if result == 1:
            return AjaxResult.success()
        elif result == 2:
            return AjaxResult.error(message("things.model.identifier.repeat"))
        else:
            return AjaxResult.error()

    def ImportByTemplateIds(self, input: ImportThingsModelInput) -> AjaxResult:  # noqa: N802  # 导入通用物模型
        repeatCount = self.thingsModelService.importByTemplateIds(input)
        if repeatCount == 0:
            return AjaxResult.success(message("import.success"))
        else:
            return AjaxResult.success(
                string_utils.format(message("things.model.import.failed.identifier.repeat"), repeatCount)
            )

    def edit(self, thingsModel: ThingsModel) -> AjaxResult:  # 修改物模型
        result = self.thingsModelService.updateThingsModel(thingsModel)
        if result == 1:
            return AjaxResult.success()
        elif result == 2:
            return AjaxResult.error(message("things.model.identifier.repeat"))
        else:
            return AjaxResult.error()

    def remove(self, modelIds: list) -> AjaxResult:  # 删除物模型
        return self.toAjax(self.thingsModelService.deleteThingsModelByModelIds(modelIds))

    def getCacheThingsModelByProductId(self, productId: int) -> AjaxResult:  # noqa: N802  # 获取缓存的JSON物模型
        return AjaxResult.success(
            message("operate.success"), self.thingsModelService.getCacheThingsModelByProductId(productId)
        )

    def temp(self, response) -> None:  # 物模型导入模板
        ExcelUtil(ThingsModel).importTemplateExcel(response, "采集点")

    def importData(self, file, tempSlaveId: int | None) -> AjaxResult:  # 导入采集点
        excelUtil = ExcelUtil(ThingsModel)
        list_ = excelUtil.importExcel(file.getInputStream())
        result = self.thingsModelService.importData(list_, tempSlaveId)
        return AjaxResult.success(result)

    def synchron(self, model: SyncModel) -> AjaxResult:  # 同步采集点模板至产品物模型
        self.thingsModelService.synchronizeVarTempToProduct(model.productIds, model.templateId)
        return AjaxResult.success()
