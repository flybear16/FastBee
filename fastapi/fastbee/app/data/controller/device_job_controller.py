"""com.fastbee.data.controller.DeviceJobController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/DeviceJobController.java):
调度任务信息操作处理."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.data.quartz.cron_utils import CronUtils
from fastbee.app.iot.domain.device_job import DeviceJob
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class DeviceJobController(BaseController):
    def __init__(self) -> None:
        self.jobService = container.bean("com.fastbee.data.service.IDeviceJobService")

    def list(self, deviceJob: DeviceJob) -> TableDataInfo:  # 查询定时任务列表
        self.startPage()
        return self.getDataTable(self.jobService.selectJobList(deviceJob))

    def export(self, response, deviceJob: DeviceJob) -> None:  # 导出定时任务列表
        rows = self.jobService.selectJobList(deviceJob)
        ExcelUtil(DeviceJob).exportExcel(response, rows, "定时任务")

    def getInfo(self, jobId: int) -> AjaxResult:  # noqa: N802  # 获取定时任务详细信息
        return AjaxResult.success(self.jobService.selectJobById(jobId))

    def add(self, job: DeviceJob) -> AjaxResult:  # 新增定时任务
        if not CronUtils.isValid(job.cronExpression):
            return self.error(string_utils.format(message("job.add.failed.cron.not.valid"), job.jobName))
        job.createBy = self.getUsername()
        return self.toAjax(self.jobService.insertJob(job))

    def edit(self, job: DeviceJob) -> AjaxResult:  # 修改定时任务
        if not CronUtils.isValid(job.cronExpression):
            return self.error(
                string_utils.format(message("job.add.failed.product.not.modbus.config"), job.jobName)
            )
        job.updateBy = self.getUsername()
        return self.toAjax(self.jobService.updateJob(job))

    def changeStatus(self, job: DeviceJob) -> AjaxResult:  # noqa: N802  # 定时任务状态修改
        new_job = self.jobService.selectJobById(job.jobId)
        if new_job is None:  # setStatus() is asked of nothing
            raise NullPointerException(None)
        new_job.status = job.status
        return self.toAjax(self.jobService.changeStatus(new_job))

    def run(self, job: DeviceJob) -> AjaxResult:  # 定时任务立即执行一次
        self.jobService.run(job)
        return AjaxResult.success()

    def remove(self, jobIds: list) -> AjaxResult:  # 删除定时任务
        self.jobService.deleteJobByIds(jobIds)
        return AjaxResult.success()
