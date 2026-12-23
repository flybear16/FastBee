"""com.fastbee.web.controller.system.SysDictTypeController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysDictTypeController.java):
the dictionary types, a CRUD list behind @PreAuthorize with an Excel export and a Redis cache."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_dict_type import SysDictType
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysDictTypeController(BaseController):
    def __init__(self) -> None:
        self.dictTypeService = container.bean("com.fastbee.system.service.ISysDictTypeService")

    def list(self, dictType: SysDictType) -> TableDataInfo:
        self.startPage()
        rows = self.dictTypeService.selectDictTypeList(dictType)
        return self.getDataTable(rows)

    def export(self, response, dictType: SysDictType) -> None:
        rows = self.dictTypeService.selectDictTypeList(dictType)
        ExcelUtil(SysDictType).exportExcel(response, rows, "字典类型")

    def getInfo(self, dictId: int) -> AjaxResult:
        return self.success(self.dictTypeService.selectDictTypeById(dictId))

    def add(self, dictionary: SysDictType) -> AjaxResult:
        if not self.dictTypeService.checkDictTypeUnique(dictionary):
            return self.error(
                string_utils.format(message("dict.add.failed.type.exists"), dictionary.dictName)
            )
        dictionary.createBy = self.getUsername()
        return self.toAjax(self.dictTypeService.insertDictType(dictionary))

    def edit(self, dictionary: SysDictType) -> AjaxResult:
        if not self.dictTypeService.checkDictTypeUnique(dictionary):
            return self.error(
                string_utils.format(message("dict.update.failed.type.exists"), dictionary.dictName)
            )
        dictionary.updateBy = self.getUsername()
        return self.toAjax(self.dictTypeService.updateDictType(dictionary))

    def remove(self, dictIds: list) -> AjaxResult:
        self.dictTypeService.deleteDictTypeByIds(dictIds)
        return self.success()

    def refreshCache(self) -> AjaxResult:
        self.dictTypeService.resetDictCache()
        return self.success()

    def optionselect(self) -> AjaxResult:
        dictTypes = self.dictTypeService.selectDictTypeAll()
        return self.success(dictTypes)
