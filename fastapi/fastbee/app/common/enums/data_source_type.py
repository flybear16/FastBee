"""com.fastbee.common.enums.DataSourceType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/DataSourceType.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class DataSourceType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.DataSourceType"
    __constants__ = ('MASTER', 'SLAVE')

    MASTER = 'MASTER'
    SLAVE = 'SLAVE'

DataSourceType.MASTER = DataSourceType('MASTER')
DataSourceType.SLAVE = DataSourceType('SLAVE')
