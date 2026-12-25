"""com.fastbee.quartz.util.ScheduleUtils (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/util/ScheduleUtils.java):
the keys a system job is scheduled under, and the job and trigger built from one."""

from __future__ import annotations

from fastbee.app.common.constant import schedule_constants as ScheduleConstants
from fastbee.app.common.exception.job.task_exception import TaskException
from fastbee.app.quartz.domain.sys_job import SysJob
from fastbee.app.quartz.util.cron_utils import CronUtils
from fastbee.app.quartz.util.job_invoke_util import JobInvokeUtil
from fastbee.quartz import (
    CronScheduleBuilder,
    JobBuilder,
    JobKey,
    Scheduler,
    TriggerBuilder,
    TriggerKey,
)
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.text import java_str


class ScheduleUtils:
    @staticmethod
    def getTriggerKey(jobId: int | None, jobGroup: str | None) -> TriggerKey:  # noqa: N802
        return TriggerKey.triggerKey(ScheduleConstants.TASK_CLASS_NAME + java_str(jobId), jobGroup)

    @staticmethod
    def getJobKey(jobId: int | None, jobGroup: str | None) -> JobKey:  # noqa: N802
        return JobKey.jobKey(ScheduleConstants.TASK_CLASS_NAME + java_str(jobId), jobGroup)

    @staticmethod
    def createScheduleJob(scheduler: Scheduler, job: SysJob) -> None:  # noqa: N802
        """The system job put in the scheduler: its invoke target checked first, and nothing
        scheduled when its cron has no next fire time."""
        JobInvokeUtil.validateInvokeTarget(job.invokeTarget)
        job_class = _quartz_job_class(job)
        job_id = job.jobId  # 构建job信息
        job_group = job.jobGroup
        job_detail = (
            JobBuilder.newJob(job_class).withIdentity(ScheduleUtils.getJobKey(job_id, job_group)).build()
        )
        cron_schedule_builder = CronScheduleBuilder.cronSchedule(job.cronExpression)  # 表达式调度构建器
        cron_schedule_builder = ScheduleUtils.handleCronScheduleMisfirePolicy(job, cron_schedule_builder)
        trigger = (  # 按新的cronExpression表达式构建一个新的trigger
            TriggerBuilder.newTrigger()
            .withIdentity(ScheduleUtils.getTriggerKey(job_id, job_group))
            .withSchedule(cron_schedule_builder)
            .build()
        )
        job_detail.job_data_map[ScheduleConstants.TASK_PROPERTIES] = job  # 放入参数，运行时的方法可以获取
        if scheduler.checkExists(ScheduleUtils.getJobKey(job_id, job_group)):  # 判断是否存在
            # 防止创建时存在数据问题 先移除，然后在执行创建操作
            scheduler.deleteJob(ScheduleUtils.getJobKey(job_id, job_group))
        next_time = CronUtils.getNextExecution(job.cronExpression)
        if next_time is not None:  # 判断任务是否过期
            scheduler.scheduleJob(job_detail, trigger)  # 执行调度任务
        if ScheduleUtils._equals(job.status, ScheduleConstants.Status.PAUSE.value):  # 暂停任务
            scheduler.pauseJob(ScheduleUtils.getJobKey(job_id, job_group))

    @staticmethod
    def handleCronScheduleMisfirePolicy(  # noqa: N802
        job: SysJob, cb: CronScheduleBuilder
    ) -> CronScheduleBuilder:
        if job.misfirePolicy is None:  # the switch over a null String
            raise NullPointerException(None)
        if job.misfirePolicy == ScheduleConstants.MISFIRE_DEFAULT:
            return cb
        if job.misfirePolicy == ScheduleConstants.MISFIRE_IGNORE_MISFIRES:
            return cb.withMisfireHandlingInstructionIgnoreMisfires()
        if job.misfirePolicy == ScheduleConstants.MISFIRE_FIRE_AND_PROCEED:
            return cb.withMisfireHandlingInstructionFireAndProceed()
        if job.misfirePolicy == ScheduleConstants.MISFIRE_DO_NOTHING:
            return cb.withMisfireHandlingInstructionDoNothing()
        raise TaskException(
            "The task misfire policy '" + job.misfirePolicy + "' cannot be used in cron schedule tasks",
            TaskException.Code.CONFIG_ERROR,
        )

    @staticmethod
    def whiteList(invokeTarget: str | None) -> bool:  # noqa: N802
        try:
            JobInvokeUtil.validateInvokeTarget(invokeTarget)
        except ServiceException:
            return False
        return True

    @staticmethod
    def _equals(left: str | None, right: str | None) -> bool:
        """getStatus().equals(..): a null status is a NullPointerException."""
        if left is None:
            raise NullPointerException(None)
        return left == right


def _quartz_job_class(sys_job: SysJob) -> str:
    """getQuartzJobClass: the job class the identity is built with — the class name, as JobBuilder
    stores it, so the firing resolves the class of this module."""
    return (
        "com.fastbee.quartz.util.QuartzJobExecution"
        if sys_job.concurrent == "0"
        else "com.fastbee.quartz.util.QuartzDisallowConcurrentExecution"
    )
