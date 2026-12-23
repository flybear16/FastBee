"""com.fastbee.common.enums.BusinessStatus (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/BusinessStatus.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class BusinessStatus(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.BusinessStatus"
    __constants__ = ('SUCCESS', 'FAIL')

    SUCCESS = 'SUCCESS'
    FAIL = 'FAIL'

BusinessStatus.SUCCESS = BusinessStatus('SUCCESS')
BusinessStatus.FAIL = BusinessStatus('FAIL')
