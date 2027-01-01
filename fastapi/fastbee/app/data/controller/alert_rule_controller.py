"""com.fastbee.data.controller.AlertRuleController — Python-only controller(自动告警的规则
管理,Java 上游无此域;清单条目 module=fastbee-port/python-only)。"""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.iot.domain.alert_rule import AlertRule
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class AlertRuleController(BaseController):
    def __init__(self) -> None:
        self.alertRuleService = container.bean("com.fastbee.iot.service.IAlertRuleService")

    def list(self, alertRule: AlertRule) -> TableDataInfo:
        self.startPage()
        return self.getDataTable(self.alertRuleService.selectAlertRuleList(alertRule))

    def getInfo(self, alertRuleId: int) -> AjaxResult:  # noqa: N802
        return AjaxResult.success(self.alertRuleService.selectAlertRuleByAlertRuleId(alertRuleId))

    def add(self, alertRule: AlertRule) -> AjaxResult:
        return self.toAjax(self.alertRuleService.insertAlertRule(alertRule))

    def edit(self, alertRule: AlertRule) -> AjaxResult:
        return self.toAjax(self.alertRuleService.updateAlertRule(alertRule))

    def remove(self, alertRuleIds: list) -> AjaxResult:
        return self.toAjax(self.alertRuleService.deleteAlertRuleByAlertRuleIds(alertRuleIds))
