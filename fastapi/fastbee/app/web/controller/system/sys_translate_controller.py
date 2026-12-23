"""com.fastbee.web.controller.system.SysTranslateController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysTranslateController.java):
the translations of one kind of thing, imported from and exported to Excel."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.sys_translate import SysTranslate
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult


class SysTranslateController(BaseController):
    def __init__(self) -> None:
        self.sysTranslateService = container.bean("com.fastbee.system.service.ISysTranslateService")

    def importSysTranslate(self, file, type, productId) -> AjaxResult:  # noqa: N803
        if file is None:
            return self.error(message("import.failed.file.null"))
        if string_utils.isEmpty(type):
            return self.error()
        rows = ExcelUtil(SysTranslate).importExcel(file.getInputStream())
        if not rows:
            return self.error(message("import.failed.data.null"))
        self.sysTranslateService.importSysTranslate(rows, type, productId)
        return self.success(message("import.success"))

    def export(self, response, sysTranslate, type, isSource) -> None:  # noqa: N803
        if string_utils.isEmpty(type):
            return
        if isSource:
            rows = self.sysTranslateService.selectSourceList(type, sysTranslate.productId)
        else:
            rows = self.sysTranslateService.selectSysTranslateList(sysTranslate, type)
        ExcelUtil(SysTranslate).exportExcel(response, rows, "翻译列表")
