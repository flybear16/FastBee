"""com.fastbee.data.controller.EventLogController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/EventLogController.java):
事件日志."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.event_log import EventLog
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class EventLogController(BaseController):
    def __init__(self) -> None:
        self.eventLogService = container.bean("com.fastbee.iot.service.IEventLogService")

    def list(self, eventLog: EventLog) -> TableDataInfo:  # 查询事件日志列表
        self.startPage()
        return self.getDataTable(self.eventLogService.selectEventLogList(eventLog))

    def export(self, response, eventLog: EventLog) -> None:  # 导出事件日志列表
        rows = self.eventLogService.selectEventLogList(eventLog)
        ExcelUtil(EventLog).exportExcel(response, rows, "事件日志数据")

    def getInfo(self, logId: int) -> AjaxResult:  # noqa: N802  # 获取事件日志详细信息
        return self.success(self.eventLogService.selectEventLogByLogId(logId))

    def add(self, eventLog: EventLog) -> AjaxResult:  # 新增事件日志
        return self.toAjax(self.eventLogService.insertEventLog(eventLog))

    def edit(self, eventLog: EventLog) -> AjaxResult:  # 修改事件日志
        return self.toAjax(self.eventLogService.updateEventLog(eventLog))

    def remove(self, logIds: list) -> AjaxResult:  # 删除事件日志
        return self.toAjax(self.eventLogService.deleteEventLogByLogIds(logIds))
