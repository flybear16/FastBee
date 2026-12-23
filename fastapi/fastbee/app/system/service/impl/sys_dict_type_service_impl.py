"""com.fastbee.system.service.impl.SysDictTypeServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysDictTypeServiceImpl.java).

The dictionary data of every type is cached in Redis at start-up (@PostConstruct: the rows with
status 0, grouped by type and sorted by dict_sort) and rewritten after each change of a type or
of its data.
"""

from __future__ import annotations

from fastbee.app.common.constant.constants import EN_US, ZH_CN
from fastbee.app.common.constant.user_constants import NOT_UNIQUE, UNIQUE
from fastbee.app.common.core.domain.entity.sys_dict_data import SysDictData
from fastbee.app.common.core.domain.entity.sys_dict_type import SysDictType
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.common.utils.dict_utils import DictUtils
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import ServiceException
from fastbee.web.text import java_str


class SysDictTypeServiceImpl:
    def __init__(self) -> None:
        self.dictTypeMapper = container.bean("com.fastbee.system.mapper.SysDictTypeMapper")
        self.dictDataMapper = container.bean("com.fastbee.system.mapper.SysDictDataMapper")

    def init(self) -> None:
        self.loadingDictCache()

    def selectDictTypeList(self, dictType: SysDictType) -> list:
        dictType.language = security_utils.getLanguage()
        return self.dictTypeMapper.selectDictTypeList(dictType)

    def selectDictTypeAll(self) -> list:
        return self.dictTypeMapper.selectDictTypeAll(security_utils.getLanguage())

    def selectDictDataByType(self, dictType: str) -> list | None:
        dictDatas = DictUtils.getDictCache(dictType)
        if string_utils.isNotEmpty(dictDatas):
            self.convertDictLabel(dictDatas, security_utils.getLanguage())
            return dictDatas
        dictDatas = self.dictDataMapper.selectDictDataByType(dictType)
        if string_utils.isNotEmpty(dictDatas):
            DictUtils.setDictCache(dictType, dictDatas)
            self.convertDictLabel(dictDatas, security_utils.getLanguage())
            return dictDatas
        return None

    def selectDictTypeById(self, dictId: int) -> SysDictType | None:
        return self.dictTypeMapper.selectDictTypeById(dictId, security_utils.getLanguage())

    def selectDictTypeByType(self, dictType: str) -> SysDictType | None:
        return self.dictTypeMapper.selectDictTypeByType(dictType, security_utils.getLanguage())

    def deleteDictTypeByIds(self, dictIds: list) -> None:
        for dictId in dictIds:
            dictType = self.selectDictTypeById(dictId)
            if self.dictDataMapper.countDictDataByType(dictType.dictType) > 0:
                raise ServiceException("{}已分配,不能删除".format(java_str(dictType.dictName)))
            self.dictTypeMapper.deleteDictTypeById(dictId)
            DictUtils.removeDictCache(dictType.dictType)

    def loadingDictCache(self) -> None:
        dictData = SysDictData()
        dictData.status = "0"
        grouped: dict[str, list] = {}
        for data in self.dictDataMapper.selectDictDataListAll(dictData):
            grouped.setdefault(data.dictType, []).append(data)
        for key, datas in grouped.items():
            DictUtils.setDictCache(key, sorted(datas, key=lambda data: data.dictSort))

    def clearDictCache(self) -> None:
        DictUtils.clearDictCache()

    def resetDictCache(self) -> None:
        self.clearDictCache()
        self.loadingDictCache()

    def insertDictType(self, dictionary: SysDictType) -> int:
        row = self.dictTypeMapper.insertDictType(dictionary)
        if row > 0:
            DictUtils.setDictCache(dictionary.dictType, None)
        return row

    @transactional
    def updateDictType(self, dictionary: SysDictType) -> int:
        oldDict = self.dictTypeMapper.selectDictTypeById(dictionary.dictId, security_utils.getLanguage())
        self.dictDataMapper.updateDictDataType(oldDict.dictType, dictionary.dictType)
        row = self.dictTypeMapper.updateDictType(dictionary)
        if row > 0:
            dictDatas = self.dictDataMapper.selectDictDataByType(dictionary.dictType)
            DictUtils.setDictCache(dictionary.dictType, dictDatas)
        return row

    def checkDictTypeUnique(self, dictionary: SysDictType) -> bool:
        dictId = -1 if string_utils.isNull(dictionary.dictId) else dictionary.dictId
        dictType = self.dictTypeMapper.checkDictTypeUnique(dictionary.dictType, security_utils.getLanguage())
        if dictType and dictType[0].dictId != dictId:
            return NOT_UNIQUE
        return UNIQUE

    @staticmethod
    def convertDictLabel(datas: list, language: str) -> None:
        if language == EN_US:
            for data in datas:
                data.dictLabel = data.dictLabel_en_US
        elif language == ZH_CN:
            for data in datas:
                data.dictLabel = data.dictLabel_zh_CN
