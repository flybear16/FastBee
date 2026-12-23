"""com.fastbee.common.enums.LimitType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/LimitType.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class LimitType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.LimitType"
    __constants__ = ('DEFAULT', 'IP', 'USER')

    DEFAULT = 'DEFAULT'
    IP = 'IP'
    USER = 'USER'

LimitType.DEFAULT = LimitType('DEFAULT')
LimitType.IP = LimitType('IP')
LimitType.USER = LimitType('USER')
