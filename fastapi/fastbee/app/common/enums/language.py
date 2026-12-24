"""com.fastbee.common.enums.Language (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/Language.java):
the app preference's language values; the constants carry them the way the enum's getValue() did."""

from __future__ import annotations


class Language:
    ZH_CN = "zh-CN"
    EN = "en-US"
    DEFAULT = "default"

    @staticmethod
    def matches(language: str) -> str:
        if language == "zh":
            return Language.ZH_CN
        else:
            return Language.EN
