"""com.fastbee.common.config.RuoYiConfig (springboot/fastbee-common/src/main/java/com/fastbee/common/config/RuoYiConfig.java).

The `fastbee` section of application.yml; `configure` stands for the @ConfigurationProperties
binding that fills the instance fields and the static ones through their setters.
"""

from __future__ import annotations

from typing import Any


def _text(value: Any) -> str | None:
    if value is None:
        return None
    return ("true" if value else "false") if isinstance(value, bool) else str(value)


class RuoYiConfig:
    name: str | None = None
    version: str | None = None
    copyrightYear: str | None = None
    demoEnabled: bool = False
    profile: str | None = None  # 文件路径，以uploadPath结尾
    addressEnabled: bool = False  # 获取ip地址开关
    captchaType: str | None = None  # 验证码类型 math 数组计算 char 字符验证

    @classmethod
    def configure(cls, section: dict | None) -> None:
        section = section or {}
        cls.name = _text(section.get("name"))
        cls.version = _text(section.get("version"))
        cls.copyrightYear = _text(section.get("copyrightYear"))
        cls.demoEnabled = bool(section.get("demoEnabled", False))
        cls.profile = _text(section.get("profile"))
        cls.addressEnabled = bool(section.get("addressEnabled", False))
        cls.captchaType = _text(section.get("captchaType"))

    @staticmethod
    def getName() -> str | None:
        return RuoYiConfig.name

    @staticmethod
    def getVersion() -> str | None:
        return RuoYiConfig.version

    @staticmethod
    def getCopyrightYear() -> str | None:
        return RuoYiConfig.copyrightYear

    @staticmethod
    def isDemoEnabled() -> bool:
        return RuoYiConfig.demoEnabled

    @staticmethod
    def getProfile() -> str | None:
        return RuoYiConfig.profile

    @staticmethod
    def isAddressEnabled() -> bool:
        return RuoYiConfig.addressEnabled

    @staticmethod
    def getCaptchaType() -> str | None:
        return RuoYiConfig.captchaType

    @staticmethod
    def getImportPath() -> str:
        return RuoYiConfig.getProfile() + "/import"

    @staticmethod
    def getAvatarPath() -> str:
        return RuoYiConfig.getProfile() + "/avatar"

    @staticmethod
    def getDownloadPath() -> str:
        return RuoYiConfig.getProfile() + "/download/"

    @staticmethod
    def getUploadPath() -> str:
        return RuoYiConfig.getProfile() + "/upload"
