"""com.fastbee.system.service.impl.AppPreferencesServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/AppPreferencesServiceImpl.java):
the app preferences read through MyBatis-Plus, paged as AppPreferencesVOs."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.enums.language import Language
from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.common.utils.bean.bean_utils import copyProperties
from fastbee.app.common.utils.security_utils import getUserId
from fastbee.app.system.domain.app_preferences import AppPreferences
from fastbee.app.system.domain.vo.app_preferences_vo import AppPreferencesVO
from fastbee.app.system.service.impl.mybatis_plus_base_mapper import (
    BaseMapper,
    LambdaQueryWrapper,
    MPPage,
)


def convertAppPreferencesVO(appPreferences: AppPreferences) -> AppPreferencesVO:  # noqa: N802
    """AppPreferencesConvert.INSTANCE.convertAppPreferencesVO."""
    vo = AppPreferencesVO()
    copyProperties(appPreferences, vo)
    return vo


class AppPreferencesServiceImpl:
    def __init__(self) -> None:
        self.baseMapper = BaseMapper("app_preferences", AppPreferences, "com.fastbee.system.mapper.AppPreferencesMapper")

    def pageAppPreferencesVO(self, appPreferences: AppPreferences) -> MPPage:  # noqa: N802
        lqw = self._buildQueryWrapper(appPreferences)
        appPreferencesPage = self.baseMapper.selectPage(
            MPPage(appPreferences.pageNum, appPreferences.pageSize), lqw
        )
        appPreferencesPage.records = [
            convertAppPreferencesVO(row) for row in appPreferencesPage.records
        ]
        return appPreferencesPage

    def selectAppPreferencesByUserId(self, userId: int | None) -> Any:  # noqa: N802
        queryWrapper = LambdaQueryWrapper()
        queryWrapper.eq(True, "user_id", userId)
        appPreferences = self.baseMapper.selectOne(queryWrapper)
        if appPreferences is None:
            appPreferences = AppPreferences()
        # 设置默认语言
        if string_utils.isEmpty(appPreferences.language):
            appPreferences.language = Language.DEFAULT
        return appPreferences

    def listAppPreferencesVO(self, appPreferences: AppPreferences) -> list:  # noqa: N802
        lqw = self._buildQueryWrapper(appPreferences)
        appPreferencesList = self.baseMapper.selectList(lqw)
        return [convertAppPreferencesVO(row) for row in appPreferencesList]

    def insertAppPreferences(self, appPreferences: AppPreferences) -> int:  # noqa: N802
        appPreferences.createTime = date_utils.getNowDate()
        return self.baseMapper.insert(appPreferences)

    def updateAppPreferences(self, appPreferences: AppPreferences) -> int:  # noqa: N802
        appPreferences.updateTime = date_utils.getNowDate()
        return self.baseMapper.updateById(appPreferences)

    def deleteAppPreferencesByUserIds(self, userIds: list) -> int:  # noqa: N802
        query = LambdaQueryWrapper()
        query.in_("user_id", list(userIds))
        return self.baseMapper.delete(query)

    def deleteAppPreferencesByUserId(self, userId: int | None) -> int:  # noqa: N802
        query = LambdaQueryWrapper()
        query.eq(True, "user_id", userId)
        return self.baseMapper.delete(query)

    def addOrUpdate(self, appPreferences: AppPreferences) -> int:  # noqa: N802
        if appPreferences.id is None:
            appPreferences.userId = getUserId()
        preferences = self.selectAppPreferencesByUserId(getUserId())
        if preferences is not None:  # never null: the read above builds one
            return self.baseMapper.updateById(appPreferences)
        else:
            return self.baseMapper.insert(appPreferences)

    def getLanguage(self, userId: int | None) -> str | None:  # noqa: N802
        appPreferences = self.selectAppPreferencesByUserId(userId)
        return appPreferences.language

    def _buildQueryWrapper(self, query: AppPreferences) -> LambdaQueryWrapper:  # noqa: N802
        params = query.params or {}  # BaseEntity.getParams()
        lqw = LambdaQueryWrapper()
        lqw.eq(query.userId is not None, "user_id", query.userId)
        lqw.eq(string_utils.isNotBlank(query.language), "language", query.language)
        lqw.eq(string_utils.isNotBlank(query.timeZone), "time_zone", query.timeZone)

        if params.get("beginTime") is not None and params.get("endTime") is not None:
            lqw.between(True, "create_time", params.get("beginTime"), params.get("endTime"))
        return lqw
