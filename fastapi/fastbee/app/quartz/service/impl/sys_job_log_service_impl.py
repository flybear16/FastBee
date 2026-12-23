"""com.fastbee.quartz.service.impl.SysJobLogServiceImpl (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/service/impl/SysJobLogServiceImpl.java):
任务调度日志."""

from __future__ import annotations

from fastbee.app.quartz.domain.sys_job_log import SysJobLog
from fastbee.web import container


class SysJobLogServiceImpl:
    def __init__(self) -> None:
        self.jobLogMapper = container.bean("com.fastbee.quartz.mapper.SysJobLogMapper")

    def selectJobLogList(self, jobLog: SysJobLog) -> list:  # noqa: N802
        return self.jobLogMapper.selectJobLogList(jobLog)

    def selectJobLogById(self, jobLogId: int | None) -> SysJobLog | None:  # noqa: N802
        return self.jobLogMapper.selectJobLogById(jobLogId)

    def addJobLog(self, jobLog: SysJobLog) -> None:  # noqa: N802
        self.jobLogMapper.insertJobLog(jobLog)

    def deleteJobLogByIds(self, logIds: list) -> int:  # noqa: N802
        return self.jobLogMapper.deleteJobLogByIds(logIds)

    def deleteJobLogById(self, jobId: int | None) -> int:  # noqa: N802
        return self.jobLogMapper.deleteJobLogById(jobId)

    def cleanJobLog(self) -> None:  # noqa: N802
        self.jobLogMapper.cleanJobLog()
