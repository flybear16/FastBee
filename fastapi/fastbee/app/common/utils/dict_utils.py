"""com.fastbee.common.utils.DictUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/DictUtils.java).

The dictionary is cached in Redis under sys_dict:<type>: a list of SysDictData written by
DictUtils.setDictCache and read back by getDictCache, through the fastjson2 serializer every
cache value goes through.  The label of one value comes back in the session language: zh-CN
reads dict_label_zh_CN, en-US dict_label_en_US, any other language the stored dict_label.
"""

from __future__ import annotations

from fastbee.app.common.constant.cache_constants import SYS_DICT_KEY
from fastbee.app.common.constant.constants import EN_US, ZH_CN
from fastbee.app.common.core.domain.entity.sys_dict_data import SysDictData
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.text import java_split, java_str


def _redisCache():  # noqa: N802
    return container.bean("com.fastbee.common.core.redis.RedisCache")


def _joins(separator: str, value: str | None) -> bool:
    """commons-lang3 containsAny(separator, value), as the Java code calls it: whether any
    character of the value is a character of the separator."""
    return value is not None and any(ch in separator for ch in value)


def _label(dictionary: SysDictData, language: str | None) -> str | None:
    if language == ZH_CN:
        return dictionary.dictLabel_zh_CN
    if language == EN_US:
        return dictionary.dictLabel_en_US
    return dictionary.dictLabel


class DictUtils:
    SEPARATOR = ","

    @staticmethod
    def setDictCache(key: str, dictDatas: list | None) -> None:
        _redisCache().setCacheObject(DictUtils.getCacheKey(key), dictDatas)

    @staticmethod
    def getDictCache(key: str) -> list | None:
        arrayCache = _redisCache().getCacheObject(DictUtils.getCacheKey(key))
        if arrayCache is not None:
            return [item if isinstance(item, SysDictData) else SysDictData(item) for item in arrayCache]
        return None

    @staticmethod
    def getDictLabel(dictType: str, dictValue: str | None, *rest: str | None) -> str | None:  # noqa: N802
        """getDictLabel(dictType, dictValue, language), or getDictLabel(dictType, dictValue, separator, language)."""
        separator, language = (DictUtils.SEPARATOR, rest[0]) if len(rest) == 1 else rest
        if string_utils.isEmpty(dictValue):
            return ""
        datas = DictUtils.getDictCache(dictType)
        if datas is None:
            return ""
        labels: list[str] = []
        if _joins(separator, dictValue):
            for dictionary in datas:
                for value in java_split(dictValue, separator):
                    if value == dictionary.dictValue:
                        labels.append(java_str(dictionary.dictLabel) + separator)
                        break
        else:
            for dictionary in datas:
                if dictValue == dictionary.dictValue:
                    return _label(dictionary, language)
        return string_utils.stripEnd("".join(labels), separator)

    @staticmethod
    def getDictValue(dictType: str, dictLabel: str | None, separator: str | None = None) -> str | None:  # noqa: N802
        """getDictValue(dictType, dictLabel), or getDictValue(dictType, dictLabel, separator)."""
        separator = DictUtils.SEPARATOR if separator is None else separator
        if string_utils.isEmpty(dictLabel):
            return ""
        datas = DictUtils.getDictCache(dictType)
        if datas is None:
            return ""
        values: list[str] = []
        if _joins(separator, dictLabel):
            for dictionary in datas:
                for label in java_split(dictLabel, separator):
                    if label == dictionary.dictLabel:
                        values.append(java_str(dictionary.dictValue) + separator)
                        break
        else:
            for dictionary in datas:
                if dictLabel == dictionary.dictLabel:
                    return dictionary.dictValue
        return string_utils.stripEnd("".join(values), separator)

    @staticmethod
    def getDictValues(dictType: str) -> str:  # noqa: N802
        datas = DictUtils.getDictCache(dictType)
        if datas is None:
            return ""
        return string_utils.stripEnd(
            "".join(java_str(dictionary.dictValue) + DictUtils.SEPARATOR for dictionary in datas),
            DictUtils.SEPARATOR,
        )

    @staticmethod
    def getDictLabels(dictType: str) -> str:  # noqa: N802
        datas = DictUtils.getDictCache(dictType)
        if datas is None:
            return ""
        return string_utils.stripEnd(
            "".join(java_str(dictionary.dictLabel) + DictUtils.SEPARATOR for dictionary in datas),
            DictUtils.SEPARATOR,
        )

    @staticmethod
    def removeDictCache(key: str) -> None:
        _redisCache().deleteObject(DictUtils.getCacheKey(key))

    @staticmethod
    def clearDictCache() -> None:
        keys = _redisCache().keys(SYS_DICT_KEY + "*")
        _redisCache().deleteObject(keys)

    @staticmethod
    def getCacheKey(configKey: str | None) -> str:  # noqa: N802
        return SYS_DICT_KEY + java_str(configKey)  # "sys_dict:null" for a null key
