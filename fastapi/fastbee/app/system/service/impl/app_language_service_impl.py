"""com.fastbee.system.service.impl.AppLanguageServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/AppLanguageServiceImpl.java):
the app language table read through MyBatis-Plus, paged as AppLanguageVOs."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import string_utils
from fastbee.app.system.domain.app_language import AppLanguage
from fastbee.app.system.domain.vo.app_language_vo import AppLanguageVO
from fastbee.app.system.service.impl.mybatis_plus_base_mapper import (
    BaseMapper,
    LambdaQueryWrapper,
    MPPage,
)


def convertAppLanguageVO(appLanguage: AppLanguage) -> AppLanguageVO:  # noqa: N802
    """AppLanguageConvert.INSTANCE.convertAppLanguageVO: every property carries over by name."""
    return AppLanguageVO(
        id=appLanguage.id,
        language=appLanguage.language,
        country=appLanguage.country,
        timeZone=appLanguage.timeZone,
        createBy=appLanguage.createBy,
        createTime=appLanguage.createTime,
        langName=appLanguage.langName,
    )


class AppLanguageServiceImpl:
    def __init__(self) -> None:
        self.appLanguageMapper = BaseMapper("app_language", AppLanguage, "com.fastbee.system.mapper.AppLanguageMapper")

    def selectAppLanguageById(self, id: int | None) -> Any:  # noqa: N802, A002
        return self.appLanguageMapper.selectById(id)

    def pageAppLanguageVO(self, appLanguage: AppLanguage) -> MPPage:  # noqa: N802
        lqw = self._buildQueryWrapper(appLanguage)
        appLanguagePage = self.appLanguageMapper.selectPage(
            MPPage(appLanguage.pageNum, appLanguage.pageSize), lqw
        )
        appLanguagePage.records = [convertAppLanguageVO(row) for row in appLanguagePage.records]
        return appLanguagePage

    def _buildQueryWrapper(self, query: AppLanguage) -> LambdaQueryWrapper:  # noqa: N802
        params = query.params or {}  # query.getParams(): the generated PageEntity has no such method
        lqw = LambdaQueryWrapper()
        lqw.eq(string_utils.isNotBlank(query.language), "language", query.language)
        lqw.eq(string_utils.isNotBlank(query.country), "country", query.country)
        lqw.eq(string_utils.isNotBlank(query.timeZone), "time_zone", query.timeZone)
        lqw.like(string_utils.isNotBlank(query.langName), "lang_name", query.langName)

        if params.get("beginTime") is not None and params.get("endTime") is not None:
            lqw.between(True, "create_time", params.get("beginTime"), params.get("endTime"))
        return lqw

    def insertAppLanguage(self, appLanguage: AppLanguage) -> int:  # noqa: N802
        return self.appLanguageMapper.insert(appLanguage)

    def updateAppLanguage(self, appLanguage: AppLanguage) -> int:  # noqa: N802
        return self.appLanguageMapper.updateById(appLanguage)

    def deleteAppLanguageByIds(self, ids: list) -> int:  # noqa: N802
        return self.appLanguageMapper.deleteBatchIds(list(ids))
