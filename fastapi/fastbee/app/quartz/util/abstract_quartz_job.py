"""com.fastbee.quartz.util.AbstractQuartzJob (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/util/AbstractQuartzJob.java):
抽象quartz调用 — the job execution every system job class inherits: the stored SysJob read out of
the context, doExecute run, and a sys_job_log row written for every run."""

from __future__ import annotations

import datetime as dt
import logging
import threading

from fastbee.app.common.constant import constants
from fastbee.app.common.constant import schedule_constants as ScheduleConstants
from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.common.utils.exception_util import ExceptionUtil
from fastbee.app.quartz.domain.sys_job import SysJob
from fastbee.app.quartz.domain.sys_job_log import SysJobLog
from fastbee.web import container
from fastbee.web.text import java_str

log = logging.getLogger("fastbee.quartz.util.AbstractQuartzJob")

# 线程本地变量: the private static ThreadLocal<Date>
thread_local = threading.local()


class AbstractQuartzJob:
    def execute(self, context) -> None:
        """Job.execute: everything runs inside the try, and a failure still writes its row."""
        sys_job = SysJob()
        _copy_bean_prop(sys_job, context.getMergedJobDataMap().get(ScheduleConstants.TASK_PROPERTIES))
        try:
            self.before(context, sys_job)
            if sys_job is not None:  # always true, as the new object is
                self.doExecute(context, sys_job)
            self.after(context, sys_job, None)
        except Exception as e:  # noqa: BLE001
            log.error("任务执行异常  - ：%s", e)
            self.after(context, sys_job, e)

    def before(self, context, sys_job: SysJob) -> None:
        """执行前"""
        thread_local.value = date_utils.getNowDate()

    def after(self, context, sys_job: SysJob, e: Exception | None) -> None:
        """执行后"""
        start_time: dt.datetime | None = getattr(thread_local, "value", None)
        thread_local.value = None

        job_log = SysJobLog()
        job_log.jobName = sys_job.jobName
        job_log.jobGroup = sys_job.jobGroup
        job_log.invokeTarget = sys_job.invokeTarget
        job_log.startTime = start_time
        job_log.stopTime = date_utils.getNowDate()
        run_ms = int((job_log.stopTime - job_log.startTime).total_seconds() * 1000)
        job_log.jobMessage = java_str(job_log.jobName) + " 总共耗时：" + str(run_ms) + "毫秒"
        if e is not None:
            job_log.status = constants.FAIL
            error_msg = string_utils.substring(ExceptionUtil.getExceptionMessage(e), 0, 2000)
            job_log.exceptionInfo = error_msg
        else:
            job_log.status = constants.SUCCESS

        # 写入数据库当中
        container.bean("com.fastbee.quartz.service.ISysJobLogService").addJobLog(job_log)

    def doExecute(self, context, sys_job: SysJob) -> None:
        """执行方法，由子类重载"""
        raise NotImplementedError


def _copy_bean_prop(target: SysJob, source: SysJob) -> None:
    """BeanUtils.copyBeanProp(sysJob, TASK_PROPERTIES): the like-named properties of the stored job
    onto the fresh instance."""
    for field in target.__fields__:
        if field.derived:  # a getter-only property is not written, as BeanWrapper does not
            continue
        setattr(target, field.name, getattr(source, field.name))
