"""com.fastbee.data.controller.translate.AppLanguageController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/translate/AppLanguageController.java):
the app language CRUD and export, answered with CommonResult."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.common_result import CommonResult
from fastbee.app.common.core.domain.common_result_factory import success
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.app_language import AppLanguage
from fastbee.app.system.domain.vo.app_language_vo import AppLanguageVO
from fastbee.web import container
from fastbee.web.servlet import HttpServletResponse


class AppLanguageController(BaseController):
    def __init__(self) -> None:
        self.appLanguageService = container.bean("com.fastbee.system.service.IAppLanguageService")

    def list(self, appLanguage: AppLanguage) -> object:  # noqa: N802  # 查询app语言列表
        voPage = self.appLanguageService.pageAppLanguageVO(appLanguage)
        return self.getDataTable(voPage.getRecords(), voPage.getTotal())

    def export(self, response: HttpServletResponse, appLanguage: AppLanguage) -> None:  # 导出app语言列表
        voPage = self.appLanguageService.pageAppLanguageVO(appLanguage)
        util = ExcelUtil(AppLanguageVO)
        util.exportExcel(response, voPage.getRecords(), "app语言数据")

    def getInfo(self, id: int) -> CommonResult:  # noqa: N802  # 获取app语言详细信息
        return success(self.appLanguageService.selectAppLanguageById(id))

    def add(self, appLanguage: AppLanguage) -> CommonResult:  # 新增app语言
        appLanguage.createBy = self.getUsername()
        return success(self.appLanguageService.insertAppLanguage(appLanguage))

    def edit(self, appLanguage: AppLanguage) -> CommonResult:  # 修改app语言
        return success(self.appLanguageService.updateAppLanguage(appLanguage))

    def remove(self, ids: list) -> CommonResult:  # 删除app语言
        return success(self.appLanguageService.deleteAppLanguageByIds(ids))
