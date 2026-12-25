"""com.fastbee.data.quartz.QuartzJobExecution (springboot/fastbee-open-api/src/main/java/com/fastbee/data/quartz/QuartzJobExecution.java):
定时任务处理（允许并发执行）."""

from __future__ import annotations

from fastbee.app.data.quartz.abstract_quartz_job import AbstractQuartzJob
from fastbee.app.data.quartz.job_invoke_util import JobInvokeUtil
from fastbee.app.iot.domain.device_job import DeviceJob


class QuartzJobExecution(AbstractQuartzJob):
    def doExecute(self, context, device_job: DeviceJob) -> None:
        JobInvokeUtil.invokeMethod(device_job)
