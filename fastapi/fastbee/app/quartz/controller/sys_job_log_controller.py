"""com.fastbee.quartz.controller.SysJobLogController (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/controller/SysJobLogController.java):
定时任务调度日志."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.quartz.domain.sys_job_log import SysJobLog
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysJobLogController(BaseController):
    def __init__(self) -> None:
        self.jobLogService = container.bean("com.fastbee.quartz.service.ISysJobLogService")

    def list(self, sysJobLog: SysJobLog) -> TableDataInfo:  # 查询定时任务调度日志列表
        self.startPage()
        return self.getDataTable(self.jobLogService.selectJobLogList(sysJobLog))

    def export(self, response, sysJobLog: SysJobLog) -> None:  # 导出定时任务调度日志列表
        rows = self.jobLogService.selectJobLogList(sysJobLog)
        ExcelUtil(SysJobLog).exportExcel(response, rows, "调度日志")

    def getInfo(self, jobLogId: int) -> AjaxResult:  # noqa: N802  # 根据调度编号获取详细信息
        return self.success(self.jobLogService.selectJobLogById(jobLogId))

    def remove(self, jobLogIds: list) -> AjaxResult:  # 删除定时任务调度日志
        return self.toAjax(self.jobLogService.deleteJobLogByIds(jobLogIds))

    def clean(self) -> AjaxResult:  # 清空定时任务调度日志
        self.jobLogService.cleanJobLog()
        return self.success()
