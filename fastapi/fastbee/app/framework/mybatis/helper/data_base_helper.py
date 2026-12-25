"""com.fastbee.framework.mybatis.helper.DataBaseHelper (springboot/fastbee-framework/src/main/java/com/fastbee/framework/mybatis/helper/DataBaseHelper.java):
which database a dynamic datasource is, from the driver's product name.

The datasources are the ``spring.datasource.dynamic.datasource`` entries of the YAML
configuration.  Java asks the product name of a live connection; the port reads it off the
JDBC URL's scheme, so a datasource that is configured but unreachable (the TDengine ``taos``
one, say) answers at once where the Java backend would wait on its connection pool."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.mybatis.enums.data_base_type import DataBaseType
from fastbee.settings import settings
from fastbee.web.errors import JavaError, NullPointerException, ServiceException
from fastbee.web.jackson import java_hash_order

DEFAULT_DATASOURCE_NAME = "master"
_PRODUCTS = (
    ("jdbc:mysql:", "MySQL"),
    ("jdbc:oracle:", "Oracle"),
    ("jdbc:postgresql:", "PostgreSQL"),
    ("jdbc:sqlserver:", "Microsoft SQL Server"),
    ("jdbc:dm:", "DM DBMS"),
)


def _datasources() -> dict[str, Any]:
    return settings.get("spring.datasource.dynamic.datasource", {}) or {}


def getDataBaseType(dataName: str | None) -> DataBaseType | None:  # noqa: N802
    """DataBaseHelper.getDataBaseType(String): the datasource's product through
    DatabaseMetaData.getDatabaseProductName().  A name that is not a datasource is asked of
    nothing, as in Java."""
    datasource = _datasources().get(dataName)  # type: ignore[arg-type]
    if datasource is None:
        raise NullPointerException(None)
    url = datasource.get("url", "") or ""
    for prefix, product in _PRODUCTS:
        if url.startswith(prefix):
            return DataBaseType.find(product)
    return DataBaseType.find("TDengine" if url.startswith("jdbc:TAOS") else url.split(":", 2)[-1])


def isMySql(dataName: str = DEFAULT_DATASOURCE_NAME) -> bool:  # noqa: N802
    return DataBaseType.MY_SQL == getDataBaseType(dataName)


def isOracle(dataName: str = DEFAULT_DATASOURCE_NAME) -> bool:  # noqa: N802
    return DataBaseType.ORACLE == getDataBaseType(dataName)


def isPostgerSql(dataName: str = DEFAULT_DATASOURCE_NAME) -> bool:  # noqa: N802
    return DataBaseType.POSTGRE_SQL == getDataBaseType(dataName)


def isSqlServer(dataName: str = DEFAULT_DATASOURCE_NAME) -> bool:  # noqa: N802
    return DataBaseType.SQL_SERVER == getDataBaseType(dataName)


def isDm(dataName: str = DEFAULT_DATASOURCE_NAME) -> bool:  # noqa: N802
    return DataBaseType.DM == getDataBaseType(dataName)


def getDataSourceNameList() -> list[str]:  # noqa: N802
    """The names of the loaded datasources, in the order a Java HashMap of them iterates."""
    return java_hash_order(list(_datasources()))


def checkTime(timeout: int | None) -> str:  # noqa: N802
    """The condition the SIP expiry job splices into selectOfflineSipDevice: whether a device's
    last_connect_time is more than timeout seconds ago, in the dialect of the master datasource.
    A null or zero timeout is an invalid condition that selects nothing."""
    if timeout is None or timeout == 0:
        # 无效条件，确保查询不会返回结果
        return ""
    if isPostgerSql():
        return "CURRENT_TIMESTAMP > last_connect_time + interval '1 seconds' * " + str(timeout)
    if isSqlServer():
        return "CURRENT_TIMESTAMP > DATEADD(SECOND, " + str(timeout) + " last_connect_time)"
    if isOracle():
        return "CURRENT_TIMESTAMP > last_connect_time + (" + str(timeout) + " / 86400)"
    if isDm():
        return "CURRENT_TIMESTAMP > DATEADD(SECOND, " + str(timeout) + ", last_connect_time)"
    if isMySql():
        return "CURRENT_TIMESTAMP > DATE_ADD(last_connect_time, INTERVAL " + str(timeout) + " SECOND)"
    raise JavaError("Unsupported database type", "java.lang.UnsupportedOperationException")


def requireReachable(dataName: str | None) -> str:
    """The datasource a ``@DS("#...")`` switch lands on.  ``strict: false`` sends an unknown name
    to the primary; a configured one that is not the primary has no driver here, which the Java
    backend shows as a connection that waits."""
    if dataName is None or dataName not in _datasources():
        return DEFAULT_DATASOURCE_NAME
    if dataName == DEFAULT_DATASOURCE_NAME:
        return dataName
    raise ServiceException(f"datasource '{dataName}' has no driver in the Python backend")
