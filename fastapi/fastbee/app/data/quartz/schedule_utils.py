"""com.fastbee.data.quartz.ScheduleUtils (springboot/fastbee-open-api/src/main/java/com/fastbee/data/quartz/ScheduleUtils.java):
the keys a device job is scheduled under, and the job and trigger built from one."""

from __future__ import annotations

from fastbee.app.common.constant import schedule_constants as ScheduleConstants
from fastbee.app.common.exception.job.task_exception import TaskException
from fastbee.app.iot.domain.device_job import DeviceJob
from fastbee.quartz import (
    CronScheduleBuilder,
    JobBuilder,
    JobKey,
    Scheduler,
    TriggerBuilder,
    TriggerKey,
)
from fastbee.web.errors import NullPointerException
from fastbee.web.text import java_str


class ScheduleUtils:
    @staticmethod
    def getTriggerKey(jobId: int | None, jobGroup: str | None) -> TriggerKey:  # noqa: N802
        return TriggerKey.triggerKey(ScheduleConstants.TASK_CLASS_NAME + java_str(jobId), jobGroup)

    @staticmethod
    def getJobKey(jobId: int | None, jobGroup: str | None) -> JobKey:  # noqa: N802
        return JobKey.jobKey(ScheduleConstants.TASK_CLASS_NAME + java_str(jobId), jobGroup)

    @staticmethod
    def createScheduleJob(scheduler: Scheduler, job: DeviceJob) -> None:  # noqa: N802
        """The job put in the scheduler under its key, with a trigger on its cron expression; a job
        already under that key is removed first.  A null misfire policy or status is a
        NullPointerException, as the switch and the equals on them are in Java."""
        job_class = _quartz_job_class(job)
        job_id = job.jobId  # 1.创建任务
        job_group = job.jobGroup
        job_detail = (
            JobBuilder.newJob(job_class).withIdentity(ScheduleUtils.getJobKey(job_id, job_group)).build()
        )

        cron_schedule_builder = CronScheduleBuilder.cronSchedule(job.cronExpression)  # 表达式调度构建器
        cron_schedule_builder = ScheduleUtils.handleCronScheduleMisfirePolicy(job, cron_schedule_builder)

        trigger = (  # 2.创建触发器，按新的cronExpression表达式构建一个新的trigger
            TriggerBuilder.newTrigger()
            .withIdentity(ScheduleUtils.getTriggerKey(job_id, job_group))
            .withSchedule(cron_schedule_builder)
            .build()
        )

        job_detail.job_data_map[ScheduleConstants.TASK_PROPERTIES] = job  # 放入参数，运行时的方法可以获取

        if scheduler.checkExists(ScheduleUtils.getJobKey(job_id, job_group)):  # 判断是否存在
            # 防止创建时存在数据问题 先移除，然后在执行创建操作
            scheduler.deleteJob(ScheduleUtils.getJobKey(job_id, job_group))

        scheduler.scheduleJob(job_detail, trigger)  # 3.任务和触发器添加到调度器

        if ScheduleUtils._equals(job.status, ScheduleConstants.Status.PAUSE.value):  # 暂停任务
            scheduler.pauseJob(ScheduleUtils.getJobKey(job_id, job_group))

    @staticmethod
    def _equals(left: str | None, right: str | None) -> bool:
        """getStatus().equals(..): a null status is a NullPointerException."""
        if left is None:
            raise NullPointerException(None)
        return left == right

    @staticmethod
    def handleCronScheduleMisfirePolicy(  # noqa: N802
        job: DeviceJob, cb: CronScheduleBuilder
    ) -> CronScheduleBuilder:
        """设置定时任务策略"""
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


def _quartz_job_class(device_job: DeviceJob) -> str:
    """得到quartz任务类: the job class the identity is built with — the class name, as JobBuilder
    stores it, so the firing resolves the class of this module."""
    return (
        "com.fastbee.data.quartz.QuartzJobExecution"
        if device_job.concurrent == "0"
        else "com.fastbee.data.quartz.QuartzDisallowConcurrentExecution"
    )
