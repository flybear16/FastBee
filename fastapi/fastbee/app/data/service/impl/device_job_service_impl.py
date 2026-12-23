"""com.fastbee.data.service.impl.DeviceJobServiceImpl (springboot/fastbee-open-api/src/main/java/com/fastbee/data/service/impl/DeviceJobServiceImpl.java):
定时任务调度信息 服务层: the job rows and, with each change of one, the scheduler's copy of it."""

from __future__ import annotations

import logging

from fastbee.app.common.constant import schedule_constants as ScheduleConstants
from fastbee.app.data.quartz.cron_utils import CronUtils
from fastbee.app.data.quartz.schedule_utils import ScheduleUtils
from fastbee.app.iot.domain.device_job import DeviceJob
from fastbee.app.quartz.util.schedule_utils import ScheduleUtils as SystemScheduleUtils
from fastbee.mybatis.tx import transactional
from fastbee.quartz import Scheduler
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException

log = logging.getLogger("fastbee.DeviceJobServiceImpl")


class DeviceJobServiceImpl:
    def __init__(self) -> None:
        self.scheduler: Scheduler = container.bean("org.quartz.Scheduler")
        self.jobMapper = container.bean("com.fastbee.iot.mapper.DeviceJobMapper")
        self.sysJobMapper = container.bean("com.fastbee.quartz.mapper.SysJobMapper")

    def init(self) -> None:
        """项目启动时，初始化定时器 (@PostConstruct): the scheduler emptied and filled from the job
        rows, so a row changed by hand is what the scheduler holds.  A system job whose target is
        not allowed is skipped."""
        self.scheduler.clear()
        for device_job in self.jobMapper.selectJobAll():  # 设备定时任务
            ScheduleUtils.createScheduleJob(self.scheduler, device_job)
        for job in self.sysJobMapper.selectJobAll():  # 系统定时任务
            try:
                SystemScheduleUtils.createScheduleJob(self.scheduler, job)
            except ServiceException as ex:
                log.error("跳过非法系统定时任务 jobId=%s, reason=%s", job.jobId, ex.message)

    def selectJobList(self, job: DeviceJob) -> list:  # noqa: N802
        return self.jobMapper.selectJobList(job)

    def selectJobById(self, jobId: int | None) -> DeviceJob | None:  # noqa: N802
        return self.jobMapper.selectJobById(jobId)

    @transactional
    def pauseJob(self, job: DeviceJob) -> int:  # noqa: N802
        """暂停任务"""
        job_id, job_group = job.jobId, job.jobGroup
        job.status = ScheduleConstants.Status.PAUSE.value
        rows = self.jobMapper.updateJob(job)
        if rows > 0:
            self.scheduler.pauseJob(ScheduleUtils.getJobKey(job_id, job_group))
        return rows

    @transactional
    def resumeJob(self, job: DeviceJob) -> int:  # noqa: N802
        """恢复任务"""
        job_id, job_group = job.jobId, job.jobGroup
        job.status = ScheduleConstants.Status.NORMAL.value
        rows = self.jobMapper.updateJob(job)
        if rows > 0:
            self.scheduler.resumeJob(ScheduleUtils.getJobKey(job_id, job_group))
        return rows

    @transactional
    def deleteJob(self, job: DeviceJob | None) -> int:  # noqa: N802
        """删除任务后，所对应的trigger也将被删除"""
        if job is None:  # getJobId() is asked of nothing
            raise NullPointerException(None)
        job_id, job_group = job.jobId, job.jobGroup
        rows = self.jobMapper.deleteJobById(job_id)
        if rows > 0:
            self.scheduler.deleteJob(ScheduleUtils.getJobKey(job_id, job_group))
        return rows

    @transactional
    def deleteJobByIds(self, jobIds: list) -> None:  # noqa: N802
        """批量删除调度信息"""
        for jobId in jobIds:
            job = self.jobMapper.selectJobById(jobId)
            self.deleteJob(job)

    @transactional
    def deleteJobByDeviceIds(self, deviceIds: list) -> None:  # noqa: N802
        """根据设备Ids批量删除调度信息"""
        device_jobs = self.jobMapper.selectShortJobListByDeviceIds(deviceIds)  # 查出所有job
        self.jobMapper.deleteJobByDeviceIds(deviceIds)  # 批量删除job
        for job in device_jobs:  # 批量删除调度器
            self.scheduler.deleteJob(ScheduleUtils.getJobKey(job.jobId, job.jobGroup))

    @transactional
    def deleteJobByAlertIds(self, alertIds: list) -> None:  # noqa: N802
        """根据告警Ids批量删除调度信息"""
        device_jobs = self.jobMapper.selectShortJobListByAlertIds(alertIds)
        self.jobMapper.deleteJobByAlertIds(alertIds)
        for job in device_jobs:
            self.scheduler.deleteJob(ScheduleUtils.getJobKey(job.jobId, job.jobGroup))

    @transactional
    def deleteJobBySceneIds(self, sceneIds: list) -> None:  # noqa: N802
        """根据场景联动Ids批量删除调度信息"""
        device_jobs = self.jobMapper.selectShortJobListBySceneIds(sceneIds)
        self.jobMapper.deleteJobBySceneIds(sceneIds)
        for job in device_jobs:
            self.scheduler.deleteJob(ScheduleUtils.getJobKey(job.jobId, job.jobGroup))

    @transactional
    def changeStatus(self, job: DeviceJob) -> int:  # noqa: N802
        """任务调度状态修改"""
        rows = 0
        status = job.status
        if ScheduleConstants.Status.NORMAL.value == status:
            rows = self.resumeJob(job)
        elif ScheduleConstants.Status.PAUSE.value == status:
            rows = self.pauseJob(job)
        return rows

    @transactional
    def run(self, job: DeviceJob) -> None:
        """立即运行任务"""
        job_id, job_group = job.jobId, job.jobGroup
        properties = self.selectJobById(job.jobId)
        self.scheduler.triggerJob(  # 参数
            ScheduleUtils.getJobKey(job_id, job_group),
            {ScheduleConstants.TASK_PROPERTIES: properties},
        )

    @transactional
    def insertJob(self, deviceJob: DeviceJob) -> int:  # noqa: N802
        """新增任务"""
        rows = self.jobMapper.insertJob(deviceJob)
        if rows > 0:
            ScheduleUtils.createScheduleJob(self.scheduler, deviceJob)
        return rows

    @transactional
    def updateJob(self, deviceJob: DeviceJob) -> int:  # noqa: N802
        """更新任务的时间表达式"""
        properties = self.selectJobById(deviceJob.jobId)
        rows = self.jobMapper.updateJob(deviceJob)
        if rows > 0:
            self.updateSchedulerJob(deviceJob, _job_group(properties))
        return rows

    def updateSchedulerJob(self, deviceJob: DeviceJob, jobGroup: str | None) -> None:  # noqa: N802
        """更新任务"""
        job_id = deviceJob.jobId
        job_key = ScheduleUtils.getJobKey(job_id, jobGroup)  # 判断是否存在
        if self.scheduler.checkExists(job_key):
            # 防止创建时存在数据问题 先移除，然后在执行创建操作
            self.scheduler.deleteJob(job_key)
        ScheduleUtils.createScheduleJob(self.scheduler, deviceJob)

    def checkCronExpressionIsValid(self, cronExpression: str | None) -> bool:  # noqa: N802
        """校验cron表达式是否有效"""
        return CronUtils.isValid(cronExpression)

    def listShortJobBySceneId(self, sceneIds: list) -> list:  # noqa: N802
        return self.jobMapper.selectShortJobListBySceneIds(sceneIds)


def _job_group(properties: DeviceJob | None) -> str | None:
    if properties is None:  # getJobGroup() is asked of nothing
        raise NullPointerException(None)
    return properties.jobGroup
