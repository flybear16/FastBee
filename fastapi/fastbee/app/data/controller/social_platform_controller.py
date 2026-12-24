"""com.fastbee.data.controller.SocialPlatformController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/SocialPlatformController.java):
第三方登录平台控制, a CRUD with an Excel export."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.social_platform import SocialPlatform
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SocialPlatformController(BaseController):
    def __init__(self) -> None:
        self.socialPlatformService = container.bean(
            "com.fastbee.iot.service.ISocialPlatformService"
        )

    def list(self, socialPlatform: SocialPlatform) -> TableDataInfo:  # 第三方登录平台分页列表
        self.startPage()
        rows = self.socialPlatformService.selectSocialPlatformList(socialPlatform)
        return self.getDataTable(rows)

    def export(self, response, socialPlatform: SocialPlatform) -> None:  # 导出第三方登录平台控制列表
        rows = self.socialPlatformService.selectSocialPlatformList(socialPlatform)
        util = ExcelUtil(SocialPlatform)
        util.exportExcel(response, rows, "第三方登录平台控制数据")

    def getInfo(self, socialPlatformId: int) -> AjaxResult:  # noqa: N802  # 获取第三方登录平台控制详细信息
        return AjaxResult.success(
            self.socialPlatformService.selectSocialPlatformBySocialPlatformId(socialPlatformId)
        )

    def add(self, socialPlatform: SocialPlatform) -> AjaxResult:  # 新增第三方登录平台控制
        socialPlatform.createBy = self.getUsername()
        return self.toAjax(self.socialPlatformService.insertSocialPlatform(socialPlatform))

    def edit(self, socialPlatform: SocialPlatform) -> AjaxResult:  # 修改第三方登录平台控制
        socialPlatform.updateBy = self.getUsername()
        return self.toAjax(self.socialPlatformService.updateSocialPlatform(socialPlatform))

    def remove(self, socialPlatformIds: list) -> AjaxResult:  # 删除第三方登录平台控制
        return self.toAjax(
            self.socialPlatformService.deleteSocialPlatformBySocialPlatformIds(socialPlatformIds)
        )
