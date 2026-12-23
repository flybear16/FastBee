"""com.fastbee.common.enums.SocialPlatformType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/SocialPlatformType.java):
the third-party platforms an account can be bound to, by the source a social user row carries."""

from __future__ import annotations

from enum import Enum


class SocialPlatformType(Enum):
    WECHAT_OPEN_WEB = ("wechat_open_web", "微信开放平台网站应用")
    WECHAT_OPEN_WEB_BIND = ("wechat_open_web_bind", "微信开放平台网站应用个人中心绑定")
    WECHAT_OPEN_MOBILE = ("wechat_open_mobile", "微信开放平台移动应用")
    WECHAT_OPEN_MINI_PROGRAM = ("wechat_open_mini_program", "微信开放平台小程序")
    QQ_OPEN_WEB = ("qq_open_web", "QQ互联网站应用")
    QQ_OPEN_APP = ("qq_open_app", "QQ互联移动应用")
    QQ_OPEN_MINI_PROGRAM = ("qq_open_mini_program", "QQ互联小程序")

    def __init__(self, sourceClient: str, desc: str):
        self.sourceClient = sourceClient
        self.desc = desc


# 查询微信绑定来源集合
listWechatPlatform = [
    SocialPlatformType.WECHAT_OPEN_WEB.sourceClient,
    SocialPlatformType.WECHAT_OPEN_MOBILE.sourceClient,
    SocialPlatformType.WECHAT_OPEN_MINI_PROGRAM.sourceClient,
]
