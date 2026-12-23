"""com.fastbee.system.service.impl.SysTranslateServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysTranslateServiceImpl.java)."""

from __future__ import annotations

from fastbee.app.common.constant.constants import (
    DICT_DATA,
    DICT_TYPE,
    MENU,
    THINGS_MODEL,
    THINGS_MODEL_TEMPLATE,
)
from fastbee.app.common.enums.translate_type import TranslateType
from fastbee.app.system.domain.sys_translate import SysTranslate
from fastbee.web import container


class SysTranslateServiceImpl:
    def __init__(self) -> None:
        self.sysTranslateMapper = container.bean("com.fastbee.system.mapper.SysTranslateMapper")

    def importSysTranslate(self, datas: list, type: str, productId: int) -> None:  # noqa: A002
        translateType = self.matchTranslateType(type)
        if translateType is None:
            return
        for sysTranslate in datas:
            sysTranslate.tableName = translateType.translateTable
            sysTranslate.productId = productId
            self.sysTranslateMapper.insertSysTranslate(sysTranslate)

    def selectSysTranslateList(self, sysTranslate: SysTranslate, type: str) -> list | None:  # noqa: A002
        translateType = self.matchTranslateType(type)
        if translateType is None:
            return None
        sysTranslate.tableName = translateType.translateTable
        return self.sysTranslateMapper.selectSysTranslateList(sysTranslate)

    def selectSourceList(self, type: str, productId: int) -> list | None:  # noqa: A002
        translateType = self.matchTranslateType(type)
        if translateType is None:
            return None
        return self.sysTranslateMapper.selectSourceList(
            translateType.sourceTable, translateType.idColumn, translateType.nameColumn, productId
        )

    def matchTranslateType(self, type: str) -> TranslateType | None:  # noqa: A002
        return {
            MENU: TranslateType.MENU_TYPE,
            DICT_DATA: TranslateType.DICT_DATA_TYPE,
            DICT_TYPE: TranslateType.DICT_TYPE_TYPE,
            THINGS_MODEL: TranslateType.THINGS_MODEL_TYPE,
            THINGS_MODEL_TEMPLATE: TranslateType.THINGS_MODEL_TEMPLATE_TYPE,
        }.get(type)
