"""com.fastbee.web.controller.system.SysDictDataController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysDictDataController.java):
the dictionary data, a CRUD list behind @PreAuthorize with an Excel export and a Redis cache."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_dict_data import SysDictData
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysDictDataController(BaseController):
    def __init__(self) -> None:
        self.dictDataService = container.bean("com.fastbee.system.service.ISysDictDataService")
        self.dictTypeService = container.bean("com.fastbee.system.service.ISysDictTypeService")

    def list(self, dictData: SysDictData) -> TableDataInfo:
        self.startPage()
        rows = self.dictDataService.selectDictDataList(dictData)
        return self.getDataTable(rows)

    def export(self, response, dictData: SysDictData) -> None:
        rows = self.dictDataService.selectDictDataList(dictData)
        ExcelUtil(SysDictData).exportExcel(response, rows, "字典数据")

    def getInfo(self, dictCode: int) -> AjaxResult:
        return self.success(self.dictDataService.selectDictDataById(dictCode))

    def dictType(self, dictType: str) -> AjaxResult:
        data = self.dictTypeService.selectDictDataByType(dictType)
        if string_utils.isNull(data):
            data = []
        return self.success(data)

    def add(self, dictionary: SysDictData) -> AjaxResult:
        dictionary.createBy = self.getUsername()
        return self.toAjax(self.dictDataService.insertDictData(dictionary))

    def edit(self, dictionary: SysDictData) -> AjaxResult:
        dictionary.updateBy = self.getUsername()
        return self.toAjax(self.dictDataService.updateDictData(dictionary))

    def remove(self, dictCodes: list) -> AjaxResult:
        self.dictDataService.deleteDictDataByIds(dictCodes)
        return self.success()
