"""com.fastbee.iot.service.impl.AuthRequestFactoryImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/AuthRequestFactoryImpl.java):
the AuthRequest for a source, built over the configured SocialPlatform; only WECHAT_OPEN_WEB and
QQ_OPEN_WEB are supported, every exception becomes a ServiceException(e.getMessage())."""

from __future__ import annotations

import logging

from fastbee.app.common.enums.social_platform_type import SocialPlatformType
from fastbee.app.iot.model.login.auth_request_wrap import AuthRequestWrap
from fastbee.app.iot.service.impl.just_auth import (
    QQ_AUTHORIZE,
    WECHAT_OPEN_AUTHORIZE,
    AuthConfig,
    AuthRequest,
)
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException

log = logging.getLogger("fastbee.auth")


class AuthRequestFactoryImpl:
    def __init__(self) -> None:
        self.iSocialPlatformService = container.bean(
            "com.fastbee.iot.service.ISocialPlatformService"
        )
        self.authStateRedisCache = container.bean(
            "com.fastbee.iot.service.impl.AuthStateRedisCache"
        )

    def getAuthRequest(self, source: str) -> AuthRequestWrap:  # noqa: N802
        try:
            lowerSource = source.lower()
            socialPlatformType = next(
                (item for item in SocialPlatformType if item.sourceClient == lowerSource), None
            )
            if socialPlatformType is None:
                raise ServiceException("未获取到第三方平台来源")
            socialPlatform = self.iSocialPlatformService.selectSocialPlatformByPlatform(lowerSource)
            authRequestWrap = AuthRequestWrap(socialPlatform=socialPlatform)
            if socialPlatform.clientId is None:  # AuthConfig.builder()... over a null row
                raise NullPointerException()
            authConfig = AuthConfig(
                clientId=socialPlatform.clientId,
                clientSecret=socialPlatform.secretKey,
                redirectUri=socialPlatform.redirectUri,
            )
            if socialPlatformType == SocialPlatformType.WECHAT_OPEN_WEB:
                authRequest = AuthRequest(
                    authConfig, WECHAT_OPEN_AUTHORIZE, self.authStateRedisCache, "WECHAT_OPEN"
                )
            elif socialPlatformType == SocialPlatformType.QQ_OPEN_WEB:
                authRequest = AuthRequest(authConfig, QQ_AUTHORIZE, self.authStateRedisCache, "QQ")
            else:
                raise ServiceException("source: " + source + ",暂不支持")
            authRequestWrap.authRequest = authRequest
            return authRequestWrap
        except Exception as error:
            raise ServiceException(str(error) or None) from error
