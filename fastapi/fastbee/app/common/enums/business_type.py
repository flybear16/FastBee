"""com.fastbee.common.enums.BusinessType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/BusinessType.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class BusinessType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.BusinessType"
    __constants__ = ('OTHER', 'INSERT', 'UPDATE', 'DELETE', 'GRANT', 'EXPORT', 'IMPORT', 'FORCE', 'GENCODE', 'CLEAN')

    OTHER = 'OTHER'
    INSERT = 'INSERT'
    UPDATE = 'UPDATE'
    DELETE = 'DELETE'
    GRANT = 'GRANT'
    EXPORT = 'EXPORT'
    IMPORT = 'IMPORT'
    FORCE = 'FORCE'
    GENCODE = 'GENCODE'
    CLEAN = 'CLEAN'

BusinessType.OTHER = BusinessType('OTHER')
BusinessType.INSERT = BusinessType('INSERT')
BusinessType.UPDATE = BusinessType('UPDATE')
BusinessType.DELETE = BusinessType('DELETE')
BusinessType.GRANT = BusinessType('GRANT')
BusinessType.EXPORT = BusinessType('EXPORT')
BusinessType.IMPORT = BusinessType('IMPORT')
BusinessType.FORCE = BusinessType('FORCE')
BusinessType.GENCODE = BusinessType('GENCODE')
BusinessType.CLEAN = BusinessType('CLEAN')
