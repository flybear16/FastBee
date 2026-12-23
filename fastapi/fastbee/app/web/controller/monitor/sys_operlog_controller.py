"""com.fastbee.web.controller.monitor.SysOperlogController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/monitor/SysOperlogController.java):
the operation log behind @PreAuthorize: a paged list, an Excel export, deletes by id and a wipe."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.sys_oper_log import SysOperLog
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysOperlogController(BaseController):
    def __init__(self) -> None:
        self.operLogService = container.bean("com.fastbee.system.service.ISysOperLogService")

    def list(self, operLog: SysOperLog) -> TableDataInfo:
        self.startPage()
        rows = self.operLogService.selectOperLogList(operLog)
        return self.getDataTable(rows)

    def export(self, response, operLog: SysOperLog) -> None:
        rows = self.operLogService.selectOperLogList(operLog)
        ExcelUtil(SysOperLog).exportExcel(response, rows, "操作日志")

    def remove(self, operIds: list) -> AjaxResult:
        return self.toAjax(self.operLogService.deleteOperLogByIds(operIds))

    def clean(self) -> AjaxResult:
        self.operLogService.cleanOperLog()
        return self.success()
