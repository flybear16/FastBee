"""com.fastbee.common.enums.OperatorType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/OperatorType.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class OperatorType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.OperatorType"
    __constants__ = ('OTHER', 'MANAGE', 'MOBILE')

    OTHER = 'OTHER'
    MANAGE = 'MANAGE'
    MOBILE = 'MOBILE'

OperatorType.OTHER = OperatorType('OTHER')
OperatorType.MANAGE = OperatorType('MANAGE')
OperatorType.MOBILE = OperatorType('MOBILE')
