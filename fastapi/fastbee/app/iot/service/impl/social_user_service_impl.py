"""com.fastbee.iot.service.impl.SocialUserServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/SocialUserServiceImpl.java):
the reads and the update the binding and unbinding do."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import string_utils
from fastbee.web import container


class SocialUserServiceImpl:
    def __init__(self) -> None:
        self.socialUserMapper = container.bean("com.fastbee.iot.mapper.SocialUserMapper")

    def selectSocialUserList(self, socialUser: Any) -> list:  # noqa: N802
        return self.socialUserMapper.selectSocialUserList(socialUser)

    def selectSocialUserBySocialUserId(self, socialUserId: int | None) -> Any:  # noqa: N802
        return self.socialUserMapper.selectSocialUserBySocialUserId(socialUserId)

    def insertSocialUser(self, socialUser: Any) -> int:  # noqa: N802
        from fastbee.app.common.utils import date_utils

        socialUser.createTime = date_utils.getNowDate()
        return self.socialUserMapper.insertSocialUser(socialUser)

    def updateSocialUser(self, socialUser: Any) -> int:  # noqa: N802
        from fastbee.app.common.utils import date_utils

        socialUser.updateTime = date_utils.getNowDate()
        return self.socialUserMapper.updateSocialUser(socialUser)

    def deleteSocialUserBySocialUserIds(self, socialUserIds: list) -> int:  # noqa: N802
        return self.socialUserMapper.deleteSocialUserBySocialUserIds(socialUserIds)

    def deleteSocialUserBySocialUserId(self, socialUserId: int | None) -> int:  # noqa: N802
        return self.socialUserMapper.deleteSocialUserBySocialUserId(socialUserId)

    def selectOneByOpenIdAndUnionId(self, openId: str | None, unionId: str | None) -> Any:  # noqa: N802
        # 根据openId或unionId获取用户第三方信息
        return self.socialUserMapper.selectOneByOpenIdAndUnionId(openId, unionId)

    def selectSysUserIdByUnionId(self, unionId: str | None) -> int | None:  # noqa: N802
        # 通过unionId查询
        if string_utils.isEmpty(unionId):
            return None
        return self.socialUserMapper.selectSysUserIdByUnionId(unionId)

    def selectBySysUserId(self, sysUserId: int | None) -> list:  # noqa: N802
        # 通过系统用户id查询已绑定信息
        return self.socialUserMapper.selectBySysUserId(sysUserId)

    def cancelBind(self, sysUserId: int | None, sourceClientList: list) -> int:  # noqa: N802
        # 取消三方登录相关信息
        return self.socialUserMapper.deleteBySysUserIdAndSourceClient(sysUserId, sourceClientList)

    def batchCancelBind(self, sysUserIds: list, sourceClientList: list) -> int:  # noqa: N802
        # 取消三方登录相关信息
        return self.socialUserMapper.deleteBySysUserIdsAndSourceClient(sysUserIds, sourceClientList)
