"""com.fastbee.iot.service.impl.EventLogServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/EventLogServiceImpl.java):
事件日志, the device events kept in iot_event_log."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.event_log import EventLog
from fastbee.web import container


class EventLogServiceImpl:
    def __init__(self) -> None:
        self.eventLogMapper = container.bean("com.fastbee.iot.mapper.EventLogMapper")

    def selectEventLogByLogId(self, logId: int | None) -> Any:  # noqa: N802
        return self.eventLogMapper.selectEventLogByLogId(logId)

    def selectEventLogList(self, eventLog: EventLog) -> list:  # noqa: N802
        return self.eventLogMapper.selectEventLogList(eventLog)

    def insertEventLog(self, eventLog: EventLog) -> int:  # noqa: N802
        eventLog.createTime = date_utils.getNowDate()
        return self.eventLogMapper.insertEventLog(eventLog)

    def insertBatch(self, list: list) -> None:  # noqa: A002  # 批量存储事件日志
        self.eventLogMapper.insertBatch(list)

    def updateEventLog(self, eventLog: EventLog) -> int:  # noqa: N802
        return self.eventLogMapper.updateEventLog(eventLog)

    def deleteEventLogByLogIds(self, logIds: list) -> int:  # noqa: N802
        return self.eventLogMapper.deleteEventLogByLogIds(logIds)

    def deleteEventLogByLogId(self, logId: int | None) -> int:  # noqa: N802
        return self.eventLogMapper.deleteEventLogByLogId(logId)

    def deleteEventLogByDeviceNumber(self, serialNumber: str | None) -> int:  # noqa: N802
        return self.eventLogMapper.deleteEventLogBySerialNumber(serialNumber)
