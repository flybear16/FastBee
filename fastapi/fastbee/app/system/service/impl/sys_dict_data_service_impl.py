"""com.fastbee.system.service.impl.SysDictDataServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysDictDataServiceImpl.java)."""

from __future__ import annotations

from fastbee.app.common.core.domain.entity.sys_dict_data import SysDictData
from fastbee.app.common.utils import security_utils
from fastbee.app.common.utils.dict_utils import DictUtils
from fastbee.web import container


class SysDictDataServiceImpl:
    def __init__(self) -> None:
        self.dictDataMapper = container.bean("com.fastbee.system.mapper.SysDictDataMapper")

    def selectDictDataList(self, dictData: SysDictData) -> list:
        dictData.language = security_utils.getLanguage()
        return self.dictDataMapper.selectDictDataList(dictData)

    def selectDictLabel(self, dictType: str, dictValue: str) -> str | None:
        return self.dictDataMapper.selectDictLabel(dictType, dictValue)

    def selectDictDataById(self, dictCode: int) -> SysDictData | None:
        return self.dictDataMapper.selectDictDataById(dictCode, security_utils.getLanguage())

    def deleteDictDataByIds(self, dictCodes: list) -> None:
        for dictCode in dictCodes:
            data = self.selectDictDataById(dictCode)
            self.dictDataMapper.deleteDictDataById(dictCode)
            dictDatas = self.dictDataMapper.selectDictDataByType(data.dictType)
            DictUtils.setDictCache(data.dictType, dictDatas)

    def insertDictData(self, data: SysDictData) -> int:
        row = self.dictDataMapper.insertDictData(data)
        if row > 0:
            dictDatas = self.dictDataMapper.selectDictDataByType(data.dictType)
            DictUtils.setDictCache(data.dictType, dictDatas)
        return row

    def updateDictData(self, data: SysDictData) -> int:
        row = self.dictDataMapper.updateDictData(data)
        if row > 0:
            dictDatas = self.dictDataMapper.selectDictDataByType(data.dictType)
            DictUtils.setDictCache(data.dictType, dictDatas)
        return row
