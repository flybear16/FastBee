"""com.fastbee.web.controller.monitor.SysLogininforController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/monitor/SysLogininforController.java):
the login log behind @PreAuthorize: a paged list, an Excel export, deletes by id, a wipe, and
the unlock of a locked-out account."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.sys_logininfor import SysLogininfor
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysLogininforController(BaseController):
    def __init__(self) -> None:
        self.logininforService = container.bean("com.fastbee.system.service.ISysLogininforService")
        self.passwordService = container.bean("com.fastbee.framework.web.service.SysPasswordService")

    def list(self, logininfor: SysLogininfor) -> TableDataInfo:
        self.startPage()
        rows = self.logininforService.selectLogininforList(logininfor)
        return self.getDataTable(rows)

    def export(self, response, logininfor: SysLogininfor) -> None:
        rows = self.logininforService.selectLogininforList(logininfor)
        ExcelUtil(SysLogininfor).exportExcel(response, rows, "登录日志")

    def remove(self, infoIds: list) -> AjaxResult:
        return self.toAjax(self.logininforService.deleteLogininforByIds(infoIds))

    def clean(self) -> AjaxResult:
        self.logininforService.cleanLogininfor()
        return self.success()

    def unlock(self, userName: str) -> AjaxResult:
        self.passwordService.clearLoginRecordCache(userName)
        return self.success()
