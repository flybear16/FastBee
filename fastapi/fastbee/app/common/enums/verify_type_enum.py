"""com.fastbee.common.enums.VerifyTypeEnum (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/VerifyTypeEnum.java):
how an unbind request proves who the user is."""

from __future__ import annotations

from enum import Enum


class VerifyTypeEnum(Enum):
    PASSWORD = (1, "账号密码验证")
    SMS = (2, "短信验证")

    def __init__(self, verifyType: int, desc: str):
        self.verifyType = verifyType
        self.desc = desc
