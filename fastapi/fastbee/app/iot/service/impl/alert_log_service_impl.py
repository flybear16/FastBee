"""com.fastbee.iot.service.impl.AlertLogServiceImpl — Python-only service(fastbee-app 的
告警日志接口需要,Java 上游无此域)。"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.alert_log import AlertLog
from fastbee.web import container


class AlertLogServiceImpl:
    def __init__(self) -> None:
        self.alertLogMapper = container.bean("com.fastbee.iot.mapper.AlertLogMapper")

    def selectAlertLogByAlertLogId(self, alertLogId: int | None) -> Any:  # noqa: N802
        return self.alertLogMapper.selectAlertLogByAlertLogId(alertLogId)

    def selectAlertLogList(self, alertLog: AlertLog) -> list:  # noqa: N802
        return self.alertLogMapper.selectAlertLogList(alertLog)

    def insertAlertLog(self, alertLog: AlertLog) -> int:  # noqa: N802
        alertLog.createTime = date_utils.getNowDate()
        return self.alertLogMapper.insertAlertLog(alertLog)

    def updateAlertLog(self, alertLog: AlertLog) -> int:  # noqa: N802
        alertLog.updateTime = date_utils.getNowDate()
        return self.alertLogMapper.updateAlertLog(alertLog)
