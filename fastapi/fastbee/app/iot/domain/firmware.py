"""com.fastbee.iot.domain.Firmware — Python-only domain(fastbee-app 的固件接口需要,
Java 上游无此域;表在 fastbee/db/python_only_schema.sql)。"""

from __future__ import annotations

from fastbee.app.common.annotation.excel import Excel
from fastbee.app.common.core.domain.base_entity import BaseEntity
from fastbee.web.jackson import Field


class Firmware(BaseEntity):
    __java_name__ = "com.fastbee.iot.domain.Firmware"

    __fields__ = (
        # 固件ID
        Field('firmwareId', 'Long', None, 'firmwareId'),
        # 固件名称
        Field('firmwareName', 'String', None, 'firmwareName'),
        # 产品ID
        Field('productId', 'Long', None, 'productId'),
        # 产品名称
        Field('productName', 'String', None, 'productName'),
        # 固件版本
        Field('version', 'Double', None, 'version'),
        # 固件文件路径
        Field('filePath', 'String', None, 'filePath'),
        # 租户ID
        Field('tenantId', 'Long', None, 'tenantId'),
        # 租户名称
        Field('tenantName', 'String', None, 'tenantName'),
        # 删除标志(0代表存在 2代表删除)
        Field('delFlag', 'String', None, 'delFlag'),
    )

    __excel__ = (
        Excel(attribute='firmwareName', name='固件名称'),
        Excel(attribute='productName', name='产品名称'),
        Excel(attribute='version', name='固件版本'),
        Excel(attribute='filePath', name='固件文件路径'),
    )
