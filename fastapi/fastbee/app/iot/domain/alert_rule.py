"""com.fastbee.iot.domain.AlertRule — Python-only domain(自动告警的规则定义,Java 上游无
此域;表在 fastbee/db/python_only_schema.sql)。上报物模型值按 identifier+operator+阈值
比对,命中写 iot_alert_log 并发 MQTT 通知。"""

from __future__ import annotations

from fastbee.app.common.annotation.excel import Excel
from fastbee.app.common.core.domain.base_entity import BaseEntity
from fastbee.web.jackson import Field


class AlertRule(BaseEntity):
    __java_name__ = "com.fastbee.iot.domain.AlertRule"

    __fields__ = (
        # 告警规则ID
        Field('alertRuleId', 'Long', None, 'alertRuleId'),
        # 告警名称
        Field('alertName', 'String', None, 'alertName'),
        # 告警级别(1提醒通知 2轻微问题 3严重警告)
        Field('alertLevel', 'Integer', None, 'alertLevel'),
        # 产品ID
        Field('productId', 'Long', None, 'productId'),
        # 产品名称
        Field('productName', 'String', None, 'productName'),
        # 物模型标识符
        Field('identifier', 'String', None, 'identifier'),
        # 比较符(> < >= <= ==)
        Field('operator', 'String', None, 'operator'),
        # 阈值
        Field('thresholdValue', 'String', None, 'thresholdValue'),
        # 静默期秒(期内同设备同规则只记一条)
        Field('silenceSeconds', 'Integer', None, 'silenceSeconds'),
        # 告警内容模板({value}为上报值)
        Field('content', 'String', None, 'content'),
        # 租户ID
        Field('tenantId', 'Long', None, 'tenantId'),
        # 租户名称
        Field('tenantName', 'String', None, 'tenantName'),
        # 是否启用(1启用 0停用)
        Field('enable', 'Integer', None, 'enable'),
        # 删除标志(0代表存在 2代表删除)
        Field('delFlag', 'String', None, 'delFlag'),
    )

    __excel__ = (
        Excel(attribute='alertName', name='告警名称'),
        Excel(attribute='alertLevel', name='告警级别'),
        Excel(attribute='productName', name='产品名称'),
        Excel(attribute='identifier', name='物模型标识符'),
        Excel(attribute='thresholdValue', name='阈值'),
    )
