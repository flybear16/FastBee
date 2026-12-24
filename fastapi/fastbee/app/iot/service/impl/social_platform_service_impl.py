"""com.fastbee.iot.service.impl.SocialPlatformServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/SocialPlatformServiceImpl.java):
the configured third-party login platforms, over the synced SocialPlatformMapper.xml."""

from __future__ import annotations

from fastbee.app.common.utils import date_utils
from fastbee.web import container


class SocialPlatformServiceImpl:
    def __init__(self) -> None:
        self.socialPlatformMapper = container.bean("com.fastbee.iot.mapper.SocialPlatformMapper")

    def selectSocialPlatformBySocialPlatformId(self, socialPlatformId: int | None):  # noqa: N802
        return self.socialPlatformMapper.selectSocialPlatformBySocialPlatformId(socialPlatformId)

    def selectSocialPlatformByPlatform(self, platform: str | None):  # noqa: N802
        return self.socialPlatformMapper.selectSocialPlatformByPlatform(platform)

    def selectSocialPlatformList(self, socialPlatform) -> list:  # noqa: N802
        return self.socialPlatformMapper.selectSocialPlatformList(socialPlatform)

    def insertSocialPlatform(self, socialPlatform) -> int:  # noqa: N802
        socialPlatform.createTime = date_utils.getNowDate()
        socialPlatform.delFlag = "0"
        return self.socialPlatformMapper.insertSocialPlatform(socialPlatform)

    def updateSocialPlatform(self, socialPlatform) -> int:  # noqa: N802
        socialPlatform.updateTime = date_utils.getNowDate()
        return self.socialPlatformMapper.updateSocialPlatform(socialPlatform)

    def deleteSocialPlatformBySocialPlatformIds(self, socialPlatformIds: list) -> int:  # noqa: N802
        return self.socialPlatformMapper.deleteSocialPlatformBySocialPlatformIds(socialPlatformIds)

    def deleteSocialPlatformBySocialPlatformId(self, socialPlatformId: int | None) -> int:  # noqa: N802
        return self.socialPlatformMapper.deleteSocialPlatformBySocialPlatformId(socialPlatformId)
