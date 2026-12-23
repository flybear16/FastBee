"""com.fastbee.iot.service.impl.SocialUserServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/SocialUserServiceImpl.java):
the reads and the update the binding and unbinding do."""

from __future__ import annotations

from typing import Any

from fastbee.web import container


class SocialUserServiceImpl:
    def __init__(self) -> None:
        self.socialUserMapper = container.bean("com.fastbee.iot.mapper.SocialUserMapper")

    def selectSocialUserList(self, socialUser: Any) -> list:  # noqa: N802
        return self.socialUserMapper.selectSocialUserList(socialUser)

    def selectSocialUserBySocialUserId(self, socialUserId: int | None) -> Any:  # noqa: N802
        return self.socialUserMapper.selectSocialUserBySocialUserId(socialUserId)

    def updateSocialUser(self, socialUser: Any) -> int:  # noqa: N802
        from fastbee.app.common.utils import date_utils

        socialUser.updateTime = date_utils.getNowDate()
        return self.socialUserMapper.updateSocialUser(socialUser)
