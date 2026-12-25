"""com.fastbee.quartz.util.QuartzDisallowConcurrentExecution (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/util/QuartzDisallowConcurrentExecution.java):
定时任务处理（禁止并发执行） — the @DisallowConcurrentExecution class the scheduler keeps from
acquiring while one of its jobs still runs."""

from __future__ import annotations

from fastbee.app.quartz.domain.sys_job import SysJob
from fastbee.app.quartz.util.abstract_quartz_job import AbstractQuartzJob
from fastbee.app.quartz.util.job_invoke_util import JobInvokeUtil


class QuartzDisallowConcurrentExecution(AbstractQuartzJob):
    def doExecute(self, context, sys_job: SysJob) -> None:
        JobInvokeUtil.invokeMethod(sys_job)
