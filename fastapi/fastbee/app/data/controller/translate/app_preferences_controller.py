"""com.fastbee.data.controller.translate.AppPreferencesController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/translate/AppPreferencesController.java):
the app user's preference CRUD and export, answered with CommonResult."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.common_result import CommonResult
from fastbee.app.common.core.domain.common_result_factory import success
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.app_preferences import AppPreferences
from fastbee.app.system.domain.vo.app_preferences_vo import AppPreferencesVO
from fastbee.web import container
from fastbee.web.servlet import HttpServletResponse


class AppPreferencesController(BaseController):
    def __init__(self) -> None:
        self.appPreferencesService = container.bean(
            "com.fastbee.system.service.IAppPreferencesService"
        )
        self.tokenService = container.bean("com.fastbee.framework.web.service.TokenService")

    def list(self, appPreferences: AppPreferences) -> object:  # 查询APP用户偏好设置列表
        voPage = self.appPreferencesService.pageAppPreferencesVO(appPreferences)
        return self.getDataTable(voPage.getRecords(), voPage.getTotal())

    def export(self, response: HttpServletResponse, appPreferences: AppPreferences) -> None:  # 导出APP用户偏好设置列表
        voPage = self.appPreferencesService.pageAppPreferencesVO(appPreferences)
        util = ExcelUtil(AppPreferencesVO)
        util.exportExcel(response, voPage.getRecords(), "APP用户偏好设置数据")

    def getInfo(self, userId: int) -> CommonResult:  # noqa: N802  # 获取APP用户偏好设置详细信息
        if userId is None:
            from fastbee.app.common.utils import security_utils

            userId = security_utils.getUserId()
        return success(self.appPreferencesService.selectAppPreferencesByUserId(userId))

    def add(self, appPreferences: AppPreferences) -> CommonResult:  # 新增或者更新APP用户偏好设置
        loginUser = self.getLoginUser()
        loginUser.language = appPreferences.language
        self.tokenService.setLoginUser(loginUser)
        return success(self.appPreferencesService.addOrUpdate(appPreferences))

    def edit(self, appPreferences: AppPreferences) -> CommonResult:  # 修改APP用户偏好设置
        return success(self.appPreferencesService.updateAppPreferences(appPreferences))

    def remove(self, userIds: list) -> CommonResult:  # 删除APP用户偏好设置
        return success(self.appPreferencesService.deleteAppPreferencesByUserIds(userIds))
