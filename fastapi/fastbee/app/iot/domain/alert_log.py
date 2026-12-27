"""com.fastbee.iot.domain.AlertLog — Python-only domain(fastbee-app 的告警日志接口需要,
Java 上游无此域;表在 fastbee/db/python_only_schema.sql)。"""

from __future__ import annotations

from fastbee.app.common.annotation.excel import Excel
from fastbee.app.common.core.domain.base_entity import BaseEntity
from fastbee.web.jackson import Field


class AlertLog(BaseEntity):
    __java_name__ = "com.fastbee.iot.domain.AlertLog"

    __fields__ = (
        # 告警日志ID
        Field('alertLogId', 'Long', None, 'alertLogId'),
        # 告警名称
        Field('alertName', 'String', None, 'alertName'),
        # 告警级别(1提醒通知 2轻微问题 3严重警告)
        Field('alertLevel', 'Integer', None, 'alertLevel'),
        # 设备ID
        Field('deviceId', 'Long', None, 'deviceId'),
        # 设备名称
        Field('deviceName', 'String', None, 'deviceName'),
        # 设备编号
        Field('serialNumber', 'String', None, 'serialNumber'),
        # 告警时间
        Field('alertTime', 'Date', None, 'alertTime', 'yyyy-MM-dd HH:mm:ss'),
        # 告警内容
        Field('content', 'String', None, 'content'),
        # 处理状态(1不需要处理 2未处理 3已处理)
        Field('processStatus', 'Integer', None, 'processStatus'),
        # 处理结果
        Field('processResult', 'String', None, 'processResult'),
        # 处理时间
        Field('processTime', 'Date', None, 'processTime', 'yyyy-MM-dd HH:mm:ss'),
        # 处理内容
        Field('processMsg', 'String', None, 'processMsg'),
        # 租户ID
        Field('tenantId', 'Long', None, 'tenantId'),
        # 租户名称
        Field('tenantName', 'String', None, 'tenantName'),
        # 删除标志(0代表存在 2代表删除)
        Field('delFlag', 'String', None, 'delFlag'),
    )

    __excel__ = (
        Excel(attribute='alertName', name='告警名称'),
        Excel(attribute='alertLevel', name='告警级别'),
        Excel(attribute='deviceName', name='设备名称'),
        Excel(attribute='serialNumber', name='设备编号'),
        Excel(attribute='alertTime', name='告警时间'),
        Excel(attribute='processStatus', name='处理状态'),
    )
