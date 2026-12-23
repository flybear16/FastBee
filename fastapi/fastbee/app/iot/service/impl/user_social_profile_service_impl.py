"""com.fastbee.iot.service.impl.UserSocialProfileServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/UserSocialProfileServiceImpl.java)."""

from __future__ import annotations

from fastbee.app.common.constant.http_status import NO_MESSAGE_ALERT
from fastbee.app.common.enums.social_platform_type import SocialPlatformType
from fastbee.app.iot.domain.social_user import SocialUser
from fastbee.app.iot.domain.user_social_profile import UserSocialProfile
from fastbee.app.iot.model.login.bind_id_value import BindIdValue
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult

BIND_REDIS_KEY = "login:bind:user:"


class UserSocialProfileServiceImpl:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.iSocialUserService = container.bean("com.fastbee.iot.service.ISocialUserService")
        # iSocialPlatformService is fetched when a ported method needs it: its class is not ported yet

    def selectUserSocialProfile(self, sysUserId: int | None) -> list[UserSocialProfile]:  # noqa: N802
        selectSocialUser = SocialUser()
        selectSocialUser.sysUserId = sysUserId
        socialUserList = self.iSocialUserService.selectSocialUserList(selectSocialUser)
        userSocialProfileList = []
        for socialUser in socialUserList:
            if socialUser.delFlag is None:  # getDelFlag().equals(...)
                raise NullPointerException(None)
            if socialUser.delFlag == "1":  # 如果是删除的标记
                continue
            userSocialProfile = UserSocialProfile()
            userSocialProfile.socialUserId = socialUser.socialUserId
            userSocialProfile.avatar = socialUser.avatar
            userSocialProfile.source = socialUser.source
            userSocialProfile.username = socialUser.username
            userSocialProfile.nickname = socialUser.nickname
            userSocialProfile.status = socialUser.status
            userSocialProfile.sourceClient = socialUser.sourceClient
            userSocialProfileList.append(userSocialProfile)
        return userSocialProfileList

    def bindUser(self, bindId: str | None, sysUserId: int | None) -> AjaxResult:  # noqa: N802
        bind_value: BindIdValue | None = self.redisCache.getCacheObject(BIND_REDIS_KEY + bindId)
        if bind_value is None:
            # 不作提示
            return AjaxResult.error("未知异常", None, code=NO_MESSAGE_ALERT)  # error(int, msg)
        social_user = self.findSocialUser(bind_value.uuid, bind_value.source)
        update_social_user = SocialUser()
        update_social_user.socialUserId = social_user.socialUserId
        update_social_user.sysUserId = sysUserId
        self.iSocialUserService.updateSocialUser(update_social_user)
        self.redisCache.deleteObject(BIND_REDIS_KEY + bindId)
        return AjaxResult.success(message("bind.success"))

    def bindSocialAccount(self, platform: str | None) -> AjaxResult:  # noqa: N802
        try:
            SocialPlatformType[platform]  # valueOf: by the constant's name
        except KeyError:
            return AjaxResult.error(message("socialLogin.platform.type.fail"))
        return AjaxResult.success()

    def unbindSocialAccount(self, socialUserId: int | None, sysUserId: int | None) -> AjaxResult:  # noqa: N802
        social_user = self.iSocialUserService.selectSocialUserBySocialUserId(socialUserId)
        if social_user is None:
            return AjaxResult.error(message("bind.account.not.exist"))
        elif not _equals(social_user.sysUserId, socialUserId):
            return AjaxResult.error(message("user.account.and.bind.account.not.match"))
        else:
            update_social_user = SocialUser()
            update_social_user.socialUserId = socialUserId
            update_social_user.sysUserId = -1
            self.iSocialUserService.updateSocialUser(update_social_user)
            return AjaxResult.success(message("unbind.success"))

    def findSocialUser(self, uuid: str | None, source: str | None) -> SocialUser | None:
        social_user = SocialUser()
        social_user.source = source
        social_user.uuid = uuid
        social_user_list = self.iSocialUserService.selectSocialUserList(social_user)
        return None if not social_user_list else social_user_list[0]


def _equals(left: int | None, right: int | None) -> bool:
    if left is None:  # getSysUserId() is asked of nothing
        raise NullPointerException(None)
    return left == right
