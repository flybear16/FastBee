"""com.fastbee.data.controller.AlertLogController — Python-only controller(fastbee-app 的
告警日志接口需要,Java 上游无此域;清单条目 module=fastbee-port/python-only)。"""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.iot.domain.alert_log import AlertLog
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class AlertLogController(BaseController):
    def __init__(self) -> None:
        self.alertLogService = container.bean("com.fastbee.iot.service.IAlertLogService")

    def list(self, alertLog: AlertLog) -> TableDataInfo:  # 查询告警日志列表
        self.startPage()
        return self.getDataTable(self.alertLogService.selectAlertLogList(alertLog))

    def getInfo(self, alertLogId: int) -> AjaxResult:  # noqa: N802  # 获取告警日志详细信息
        return AjaxResult.success(self.alertLogService.selectAlertLogByAlertLogId(alertLogId))

    def add(self, alertLog: AlertLog) -> AjaxResult:  # 新增告警日志
        return self.toAjax(self.alertLogService.insertAlertLog(alertLog))

    def edit(self, alertLog: AlertLog) -> AjaxResult:  # 修改告警日志
        return self.toAjax(self.alertLogService.updateAlertLog(alertLog))
