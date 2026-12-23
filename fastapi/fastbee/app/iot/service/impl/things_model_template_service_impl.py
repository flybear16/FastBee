"""com.fastbee.iot.service.impl.ThingsModelTemplateServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ThingsModelTemplateServiceImpl.java):
通用物模型, the thing models shared between products: a CRUD list, the register address a
modbus template carries, and the import of collection points from a spreadsheet."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from fastbee import fastjson
from fastbee.app.common.utils import date_utils, security_utils, string_utils
from fastbee.app.iot.model.varTemp.enum_class import EnumClass
from fastbee.app.iot.service.impl.category_service_impl import GENERAL, TENANT, has_role
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException, get_message
from fastbee.web.i18n import message
from fastbee.web.text import java_parse_int, java_split, java_str

log = logging.getLogger("fastbee")

SLAVE_ID_INDEX = "iot_things_modes_slaveId_reg"


class ThingsModelTemplateServiceImpl:
    def __init__(self) -> None:
        self.thingsModelTemplateMapper = container.bean("com.fastbee.iot.mapper.ThingsModelTemplateMapper")

    def selectThingsModelTemplateByTemplateId(self, templateId: int | None) -> Any:  # noqa: N802
        return self.thingsModelTemplateMapper.selectThingsModelTemplateByTemplateId(templateId)

    def selectThingsModelTemplateList(self, thingsModelTemplate: Any) -> list:
        user = security_utils.getLoginUser().user
        if has_role(user.roles, TENANT):  # 租户
            thingsModelTemplate.tenantId = user.userId
        return self.thingsModelTemplateMapper.selectThingsModelTemplateList(thingsModelTemplate)

    def insertThingsModelTemplate(self, template: Any) -> int:
        try:
            template.isSys = 1  # 判断是否为管理员
            user = security_utils.getLoginUser().user
            if has_role(user.roles, TENANT, GENERAL):
                template.isSys = 0
            template.tenantId = user.userId
            template.tenantName = user.userName
            template.createTime = date_utils.getNowDate()
            if string_utils.isNotEmpty(template.regStr):  # 兼容modbus设备
                if template.regStr.endswith("H"):
                    _hexadecimal(template)  # 16进制
                else:
                    _decimal(template)  # 标识符为寄存器地址
            return self.thingsModelTemplateMapper.insertThingsModelTemplate(template)
        except Exception as e:
            text = get_message(e)
            if text is None:  # e.getMessage() of a null dereference: the same null dereference again
                raise NullPointerException(None) from None
            if SLAVE_ID_INDEX in text:
                raise ServiceException(message("things.model.register.address.repeat")) from None
            raise ServiceException(text) from None

    def updateThingsModelTemplate(self, template: Any) -> int:
        template.updateTime = date_utils.getNowDate()
        # 兼容modbus设备: the identifier is the register address
        if string_utils.isNotEmpty(template.regStr) and template.regStr != "null":
            _decimal(template)  # 标识符为寄存器地址
            if template.regStr.endswith("H"):
                _hexadecimal(template)  # 16进制
        return self.thingsModelTemplateMapper.updateThingsModelTemplate(template)

    def updateTemplateByTempSlaveId(self, template: Any) -> int:  # 根据从机关联id更新模板信息
        template.updateTime = date_utils.getNowDate()
        return self.thingsModelTemplateMapper.updateTemplateByTempSlaveId(template)

    def deleteThingsModelTemplateByTemplateIds(self, templateIds: list) -> int:  # noqa: N802
        return self.thingsModelTemplateMapper.deleteThingsModelTemplateByTemplateIds(templateIds)

    def deleteThingsModelTemplateByTemplateId(self, templateId: int | None) -> int:  # noqa: N802
        return self.thingsModelTemplateMapper.deleteThingsModelTemplateByTemplateId(templateId)

    def selectAllByTemplateId(self, templateId: int | None) -> list:  # 根据模板id查询从机采集点列表
        return self.thingsModelTemplateMapper.selectAllByTemplateId(templateId)

    def importData(self, lists: list, tempSlaveId: str | None) -> str:  # 导入采集点数据
        if tempSlaveId is None or not lists:
            raise ServiceException(message("things.model.import.data.exception"))
        success = 0
        failure = 0
        succSb = ""
        failSb = ""
        for model in lists:
            try:
                self._parseSpecs(model)  # 处理数据定义
                model.tempSlaveId = tempSlaveId
                self.insertThingsModelTemplate(model)
                success += 1
                succSb += "<br/>" + str(success) + ",采集点: " + java_str(model.templateName)
            except Exception as e:
                log.error("导入错误：", exc_info=e)
                failure += 1
                failSb += "<br/>" + str(failure) + ",采集点: " + java_str(model.templateName) + "导入失败"
        if failure > 0:
            raise ServiceException(failSb)
        return succSb

    def _parseSpecs(self, model: Any) -> None:
        specs: dict[str, Any] = {}  # a JSONObject: insertion order
        datatype = model.datatype
        limitValue = model.limitValue
        if limitValue is not None and limitValue != "":
            values = java_split(limitValue.strip(), "/")
            if datatype is None:  # switch over a null string
                raise NullPointerException(None)
            if datatype == "integer":
                specs["max"] = Decimal(values[1])
                specs["min"] = Decimal(values[0])
                specs["type"] = datatype
                specs["unit"] = model.unit
                specs["step"] = 0
            elif datatype == "bool":
                specs["type"] = datatype
                specs["trueText"] = values[1]
                specs["falseText"] = values[0]
            elif datatype == "enum":
                list_ = []
                for value in values:
                    params = java_split(value, ":")
                    enumCls = EnumClass()
                    enumCls.text = params[1]
                    enumCls.value = params[0]
                    list_.append(enumCls)
                specs["type"] = datatype
                specs["enumList"] = list_
            model.specs = fastjson.dumps(specs, class_names=False)


def _decimal(template: Any) -> None:
    """A decimal register address: the identifier is the address as written."""
    template.identifier = template.regStr
    template.regAddr = java_parse_int(template.regStr)


def _hexadecimal(template: Any) -> None:
    """An address ending in H is hexadecimal and becomes the identifier."""
    hex_ = template.regStr.replace("H", "")
    address = java_parse_int(hex_, 16)
    template.regAddr = address
    template.identifier = java_str(address)
