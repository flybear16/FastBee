"""com.fastbee.quartz.service.impl.SysJobServiceImpl (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/service/impl/SysJobServiceImpl.java):
系统定时任务: the sys_job rows and, with each change of one, the scheduler's copy of it."""

from __future__ import annotations

import logging

from fastbee.app.common.constant import schedule_constants as ScheduleConstants
from fastbee.app.common.utils import string_utils
from fastbee.app.quartz.domain.sys_job import SysJob
from fastbee.app.quartz.util.job_invoke_util import JobInvokeUtil
from fastbee.app.quartz.util.schedule_utils import ScheduleUtils
from fastbee.mybatis.tx import transactional
from fastbee.quartz import Scheduler
from fastbee.web import container
from fastbee.web.errors import ServiceException

log = logging.getLogger("fastbee.SysJobServiceImpl")


class SysJobServiceImpl:
    def __init__(self) -> None:
        self.scheduler: Scheduler = container.bean("org.quartz.Scheduler")
        self.jobMapper = container.bean("com.fastbee.quartz.mapper.SysJobMapper")

    def init(self) -> None:
        """项目启动时 (@PostConstruct): the scheduler emptied and refilled from sys_job; a job
        whose invoke target is not allowed is skipped."""
        self.scheduler.clear()
        for job in self.jobMapper.selectJobAll():
            try:
                ScheduleUtils.createScheduleJob(self.scheduler, job)
            except ServiceException as ex:
                log.error("跳过非法系统定时任务 jobId=%s, reason=%s", job.jobId, ex.message)

    def selectJobList(self, job: SysJob) -> list:  # noqa: N802
        return self.jobMapper.selectJobList(job)

    def selectJobById(self, jobId: int | None) -> SysJob | None:  # noqa: N802
        return self.jobMapper.selectJobById(jobId)

    @transactional
    def pauseJob(self, job: SysJob) -> int:  # noqa: N802
        job_id, job_group = job.jobId, job.jobGroup
        job.status = ScheduleConstants.Status.PAUSE.value
        rows = self.jobMapper.updateJob(job)
        if rows > 0:
            self.scheduler.pauseJob(ScheduleUtils.getJobKey(job_id, job_group))
        return rows

    @transactional
    def resumeJob(self, job: SysJob) -> int:  # noqa: N802
        job = self._requireJob(job.jobId)
        JobInvokeUtil.validateInvokeTarget(job.invokeTarget)
        job_id, job_group = job.jobId, job.jobGroup
        job.status = ScheduleConstants.Status.NORMAL.value
        rows = self.jobMapper.updateJob(job)
        if rows > 0:
            self.scheduler.resumeJob(ScheduleUtils.getJobKey(job_id, job_group))
        return rows

    @transactional
    def deleteJob(self, job: SysJob) -> int:  # noqa: N802
        job_id, job_group = job.jobId, job.jobGroup
        rows = self.jobMapper.deleteJobById(job_id)
        if rows > 0:
            self.scheduler.deleteJob(ScheduleUtils.getJobKey(job_id, job_group))
        return rows

    @transactional
    def deleteJobByIds(self, jobIds: list) -> None:  # noqa: N802
        for job_id in jobIds:
            job = self.jobMapper.selectJobById(job_id)
            self.deleteJob(job)

    @transactional
    def changeStatus(self, job: SysJob) -> int:  # noqa: N802
        rows = 0
        status = job.status
        if ScheduleConstants.Status.NORMAL.value == status:
            rows = self.resumeJob(job)
        elif ScheduleConstants.Status.PAUSE.value == status:
            rows = self.pauseJob(job)
        return rows

    @transactional
    def insertJob(self, job: SysJob) -> int:  # noqa: N802
        JobInvokeUtil.validateInvokeTarget(job.invokeTarget)
        job.status = ScheduleConstants.Status.PAUSE.value
        rows = self.jobMapper.insertJob(job)
        if rows > 0:
            ScheduleUtils.createScheduleJob(self.scheduler, job)
        return rows

    @transactional
    def updateJob(self, job: SysJob) -> int:  # noqa: N802
        properties = self._requireJob(job.jobId)
        target = properties.invokeTarget if string_utils.isEmpty(job.invokeTarget) else job.invokeTarget
        JobInvokeUtil.validateInvokeTarget(target)
        rows = self.jobMapper.updateJob(job)
        if rows > 0:
            self.updateSchedulerJob(self._requireJob(job.jobId), properties.jobGroup)
        return rows

    def updateSchedulerJob(self, job: SysJob, jobGroup: str | None) -> None:  # noqa: N802
        JobInvokeUtil.validateInvokeTarget(job.invokeTarget)
        job_key = ScheduleUtils.getJobKey(job.jobId, jobGroup)
        if self.scheduler.checkExists(job_key):
            self.scheduler.deleteJob(job_key)
        ScheduleUtils.createScheduleJob(self.scheduler, job)

    def run(self, job: SysJob) -> bool:  # noqa: N802
        properties = self.selectJobById(job.jobId)
        if properties is None:
            return False
        JobInvokeUtil.validateInvokeTarget(properties.invokeTarget)
        job_key = ScheduleUtils.getJobKey(properties.jobId, properties.jobGroup)
        if self.scheduler.checkExists(job_key):
            self.scheduler.triggerJob(job_key, {ScheduleConstants.TASK_PROPERTIES: properties})
            return True
        return False

    def checkCronExpressionIsValid(self, cronExpression: str | None) -> bool:  # noqa: N802
        from fastbee.app.data.quartz.cron_utils import CronUtils

        return CronUtils.isValid(cronExpression)

    def _requireJob(self, jobId: int | None) -> SysJob:
        job = self.selectJobById(jobId)
        if job is None:
            raise ServiceException("定时任务不存在")
        return job
