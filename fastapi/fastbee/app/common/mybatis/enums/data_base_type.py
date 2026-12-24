"""com.fastbee.common.mybatis.enums.DataBaseType (springboot/fastbee-common/src/main/java/com/fastbee/common/mybatis/enums/DataBaseType.java):
the databases the backend tells apart, by the product name their driver reports."""

from __future__ import annotations

from enum import Enum


class DataBaseType(Enum):
    MY_SQL = "MySQL"
    ORACLE = "Oracle"
    POSTGRE_SQL = "PostgreSQL"
    SQL_SERVER = "Microsoft SQL Server"
    DM = "DM DBMS"

    @property
    def type(self) -> str:  # noqa: A003
        return self.value

    @classmethod
    def find(cls, databaseProductName: str | None) -> "DataBaseType | None":  # noqa: N803
        """The type whose product name equals the given one, blank or unknown being None."""
        if databaseProductName is None or not databaseProductName.strip():
            return None
        for member in cls:
            if member.value == databaseProductName:
                return member
        return None
