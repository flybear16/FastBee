"""com.fastbee.iot.service.impl.AlertRuleServiceImpl — Python-only(自动告警的规则管理与
触发引擎,Java 上游无此域;SceneContext 里上游组装过 alertPushParams 但落库与推送均未接上)。

设备上报物模型值解析完成后调 ``checkReport``:按产品取启用规则,对数值型上报值做
identifier+比较符+阈值 比对;命中且不在静默期则写 iot_alert_log、以 server 身份发一条
MQTT 到 ``/{productId}/{serialNumber}/alert/post``。告警链路的任何失败只记日志,不阻断
上报主流程。"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.alert_log import AlertLog
from fastbee.app.iot.domain.alert_rule import AlertRule
from fastbee.web import container

log = logging.getLogger("fastbee.AlertRuleService")

# 比较符注册表:规则表的 operator 到 float 比较谓词;未知操作符的规则跳过。
_OPERATORS = {
    ">": lambda value, threshold: value > threshold,
    "<": lambda value, threshold: value < threshold,
    ">=": lambda value, threshold: value >= threshold,
    "<=": lambda value, threshold: value <= threshold,
    "==": lambda value, threshold: value == threshold,
}

SILENCE_KEY = "alert:silence:{ruleId}:{serialNumber}"


class AlertRuleServiceImpl:
    def __init__(self) -> None:
        self.alertRuleMapper = container.bean("com.fastbee.iot.mapper.AlertRuleMapper")
        self.alertLogMapper = container.bean("com.fastbee.iot.mapper.AlertLogMapper")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.mqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")  # noqa: N815

    def selectAlertRuleByAlertRuleId(self, alertRuleId: int | None) -> Any:  # noqa: N802
        return self.alertRuleMapper.selectAlertRuleByAlertRuleId(alertRuleId)

    def selectAlertRuleList(self, alertRule: AlertRule) -> list:  # noqa: N802
        return self.alertRuleMapper.selectAlertRuleList(alertRule)

    def insertAlertRule(self, alertRule: AlertRule) -> int:  # noqa: N802
        if alertRule.silenceSeconds is None:
            alertRule.silenceSeconds = 3600
        alertRule.createTime = date_utils.getNowDate()
        return self.alertRuleMapper.insertAlertRule(alertRule)

    def updateAlertRule(self, alertRule: AlertRule) -> int:  # noqa: N802
        alertRule.updateTime = date_utils.getNowDate()
        return self.alertRuleMapper.updateAlertRule(alertRule)

    def deleteAlertRuleByAlertRuleIds(self, alertRuleIds: list) -> int:  # noqa: N802
        return self.alertRuleMapper.deleteAlertRuleByAlertRuleIds(alertRuleIds)

    # /** 设备上报物模型值后的告警比对;items 为 ThingsModelSimpleItem(id/value 均为字符串) */
    def checkReport(self, serialNumber: str, productId: int | None, deviceName: str | None, items: list) -> None:
        if not items or productId is None:
            return
        try:
            rules = self.alertRuleMapper.selectEnabledAlertRulesByProductId(productId)
            for rule in rules or []:
                for item in items:
                    if getattr(item, "id", None) != rule.identifier:
                        continue
                    value = getattr(item, "value", None)
                    try:
                        number = float(value)
                    except (TypeError, ValueError):
                        continue  # 第一版只做数值比对
                    self._check_rule(rule, serialNumber, deviceName, value, number)
        except Exception as error:  # noqa: BLE001 -- 告警失败不阻断上报主流程
            log.error("告警规则比对失败 sn=%s: %s", serialNumber, error, exc_info=error)

    def _check_rule(self, rule: AlertRule, serialNumber: str, deviceName: str | None, value: str, number: float) -> None:
        compare = _OPERATORS.get(rule.operator)
        if compare is None:
            return
        try:
            threshold = float(rule.thresholdValue)
        except (TypeError, ValueError):
            return
        if not compare(number, threshold):
            return
        key = SILENCE_KEY.format(ruleId=rule.alertRuleId, serialNumber=serialNumber)
        if self.redisCache.containsKey(key):
            return  # 静默期内同设备同规则只记一条
        self.redisCache.setCacheObject(key, 1, timeout=rule.silenceSeconds or 3600)
        self._fire(rule, serialNumber, deviceName, value)

    def _fire(self, rule: AlertRule, serialNumber: str, deviceName: str | None, value: str) -> None:
        content = (rule.content or f"{rule.alertName}:{{value}}").replace("{value}", str(value))
        now = date_utils.getNowDate()
        alertLog = AlertLog()
        alertLog.alertName = rule.alertName
        alertLog.alertLevel = rule.alertLevel
        alertLog.deviceName = deviceName
        alertLog.serialNumber = serialNumber
        alertLog.alertTime = now
        alertLog.content = content
        alertLog.processStatus = 2  # 未处理
        alertLog.createTime = now
        self.alertLogMapper.insertAlertLog(alertLog)
        message = json.dumps(
            {
                "alertRuleId": rule.alertRuleId,
                "alertName": rule.alertName,
                "alertLevel": rule.alertLevel,
                "serialNumber": serialNumber,
                "deviceName": deviceName,
                "identifier": rule.identifier,
                "value": value,
                "content": content,
                "alertTime": now.strftime("%Y-%m-%d %H:%M:%S") if hasattr(now, "strftime") else str(now),
            },
            ensure_ascii=False,
        )
        topic = f"/{rule.productId}/{serialNumber}/alert/post"
        self.mqttClient.publish(1, False, topic, message)
        log.info("告警触发 sn=%s rule=%s value=%s -> %s", serialNumber, rule.alertName, value, topic)
