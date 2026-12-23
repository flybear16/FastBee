"""com.fastbee.quartz.controller.SysJobController (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/controller/SysJobController.java):
定时任务信息操作处理."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.data.quartz.cron_utils import CronUtils
from fastbee.app.quartz.domain.sys_job import SysJob
from fastbee.app.quartz.util.schedule_utils import ScheduleUtils
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysJobController(BaseController):
    def __init__(self) -> None:
        self.jobService = container.bean("com.fastbee.quartz.service.ISysJobService")

    def list(self, sysJob: SysJob) -> TableDataInfo:  # 查询定时任务列表
        self.startPage()
        return self.getDataTable(self.jobService.selectJobList(sysJob))

    def export(self, response, sysJob: SysJob) -> None:  # 导出定时任务列表
        rows = self.jobService.selectJobList(sysJob)
        ExcelUtil(SysJob).exportExcel(response, rows, "定时任务")

    def getInfo(self, jobId: int) -> AjaxResult:  # noqa: N802  # 获取定时任务详细信息
        return self.success(self.jobService.selectJobById(jobId))

    def add(self, job: SysJob) -> AjaxResult:  # 新增定时任务
        if not CronUtils.isValid(job.cronExpression):
            return self.error("新增任务'" + str(job.jobName) + "'失败，Cron表达式不正确")
        if not ScheduleUtils.whiteList(job.invokeTarget):
            return self.error("新增任务失败，调用格式不正确或目标方法及参数不在允许列表中")
        job.createBy = self.getUsername()
        return self.toAjax(self.jobService.insertJob(job))

    def edit(self, job: SysJob) -> AjaxResult:  # 修改定时任务
        if not CronUtils.isValid(job.cronExpression):
            return self.error("修改任务'" + str(job.jobName) + "'失败，Cron表达式不正确")
        if not ScheduleUtils.whiteList(job.invokeTarget):
            return self.error("修改任务失败，调用格式不正确或目标方法及参数不在允许列表中")
        job.updateBy = self.getUsername()
        return self.toAjax(self.jobService.updateJob(job))

    def changeStatus(self, job: SysJob) -> AjaxResult:  # noqa: N802  # 定时任务状态修改
        new_job = self.jobService.selectJobById(job.jobId)
        if new_job is None:  # setStatus() is asked of nothing
            raise NullPointerException(None)
        new_job.status = job.status
        return self.toAjax(self.jobService.changeStatus(new_job))

    def run(self, job: SysJob) -> AjaxResult:  # 定时任务立即执行一次
        result = self.jobService.run(job)
        return self.success() if result else self.error("任务不存在或已过期！")

    def remove(self, jobIds: list) -> AjaxResult:  # 删除定时任务
        self.jobService.deleteJobByIds(jobIds)
        return self.success()
