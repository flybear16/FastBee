"""com.fastbee.data.quartz.QuartzDisallowConcurrentExecution (springboot/fastbee-open-api/src/main/java/com/fastbee/data/quartz/QuartzDisallowConcurrentExecution.java):
定时任务处理（禁止并发执行） — the @DisallowConcurrentExecution class the scheduler keeps from
acquiring while one of its jobs still runs."""

from __future__ import annotations

from fastbee.app.data.quartz.abstract_quartz_job import AbstractQuartzJob
from fastbee.app.data.quartz.job_invoke_util import JobInvokeUtil
from fastbee.app.iot.domain.device_job import DeviceJob


class QuartzDisallowConcurrentExecution(AbstractQuartzJob):
    def doExecute(self, context, device_job: DeviceJob) -> None:
        JobInvokeUtil.invokeMethod(device_job)
