"""What a failed statement comes out as.

MyBatis reports a failed statement as a ``PersistenceException`` whose text is the session's
wrapper line followed by its ErrorContext.  mybatis-spring then hands the SQLException inside it to
Spring's translator chain, which names a ``DataAccessException`` with the PersistenceException's
text as its task.  GlobalExceptionHandler answers ``e.getMessage()`` of what is left.

The three steps follow the bytecode of MyBatis 3.5.10, mybatis-spring 2.1.1, spring-jdbc 5.3.39
and Connector/J 8.0.33.  Seen on the running Java backend (docs/baseline/write.json): inserts without a default for a
NOT NULL column (1364), a value too long for its column (1406, MysqlDataTruncation), two syntax
errors (1064, 1146), a NOT NULL violation outside the error-code list (1048, through the subclass
translator) and a Druid wall rejection.  The other branches follow the bytecode and may be
corrected when a route reaches them.
"""

from __future__ import annotations

import functools
import json
import os
from pathlib import Path
from typing import Any

from fastbee.db.engine import SqlError

# The running jar; it appears in the resource line of the ErrorContext and is scrubbed by the harness.
JAR = os.environ.get(
    "FASTBEE_JAR",
    str(
        Path(__file__).resolve().parents[3] / "springboot" / "fastbee-admin" / "target" / "fastbee-admin.jar"
    ),
)
MODULES = (
    Path(__file__).resolve().parents[1] / "mapper_xml" / "_modules.json"
)  # written by tools/sync_resources.py
MAPPER_ROOT = MODULES.parent

# SQLErrorCodeSQLExceptionTranslator: sql-error-codes.xml, the MySQL entry
BAD_GRAMMAR_CODES = frozenset({1054, 1064, 1146})
DUPLICATE_KEY_CODES = frozenset({1062})
INTEGRITY_CODES = frozenset({630, 839, 840, 893, 1169, 1215, 1216, 1217, 1364, 1451, 1452, 1557})
RESOURCE_FAILURE_CODES = frozenset({1})
LOCK_CODES = frozenset({1205, 3572})
DEADLOCK_CODES = frozenset({1213})

# Connector/J's own SQL99 states, for an error the server reports as HY000 (MysqlErrorNumbers.mysqlToSqlState)
_SQL99_RANGES = (
    (1022, 1022, "23000"),
    (1037, 1038, "HY001"),
    (1040, 1040, "08004"),
    (1042, 1043, "08S01"),
    (1044, 1044, "42000"),
    (1045, 1045, "28000"),
    (1046, 1046, "3D000"),
    (1047, 1047, "08S01"),
    (1048, 1048, "23000"),
    (1049, 1049, "42000"),
    (1050, 1050, "42S01"),
    (1051, 1051, "42S02"),
    (1052, 1052, "23000"),
    (1053, 1053, "08S01"),
    (1054, 1054, "42S22"),
    (1055, 1057, "42000"),
    (1058, 1058, "21S01"),
    (1059, 1059, "42000"),
    (1060, 1060, "42S21"),
    (1061, 1061, "42000"),
    (1062, 1062, "23000"),
    (1063, 1075, "42000"),
    (1080, 1081, "08S01"),
    (1082, 1082, "42S12"),
    (1083, 1084, "42000"),
    (1090, 1091, "42000"),
    (1101, 1104, "42000"),
    (1106, 1107, "42000"),
    (1109, 1109, "42S02"),
    (1110, 1110, "42000"),
    (1112, 1113, "42000"),
    (1115, 1115, "42000"),
    (1118, 1118, "42000"),
    (1120, 1121, "42000"),
    (1131, 1133, "42000"),
    (1136, 1136, "21S01"),
    (1138, 1138, "22004"),
    (1139, 1145, "42000"),
    (1146, 1146, "42S02"),
    (1147, 1149, "42000"),
    (1152, 1161, "08S01"),
    (1162, 1164, "42000"),
    (1166, 1167, "42000"),
    (1169, 1169, "23000"),
    (1170, 1173, "42000"),
    (1176, 1178, "42000"),
    (1179, 1179, "25000"),
    (1184, 1184, "08S01"),
    (1189, 1190, "08S01"),
    (1203, 1203, "42000"),
    (1205, 1205, "40001"),
    (1207, 1207, "25000"),
    (1211, 1211, "42000"),
    (1213, 1213, "40001"),
    (1216, 1217, "23000"),
    (1218, 1218, "08S01"),
    (1222, 1222, "21000"),
    (1226, 1227, "42000"),
    (1230, 1232, "42000"),
    (1234, 1235, "42000"),
    (1239, 1239, "42000"),
    (1241, 1242, "21000"),
    (1247, 1247, "42S22"),
    (1248, 1248, "42000"),
    (1249, 1249, "01000"),
    (1250, 1250, "42000"),
    (1251, 1251, "08004"),
    (1252, 1253, "42000"),
    (1261, 1262, "01000"),
    (1263, 1263, "22004"),
    (1264, 1264, "22003"),
    (1265, 1265, "01000"),
    (1280, 1281, "42000"),
    (1286, 1286, "42000"),
    (1292, 1292, "22007"),
    (1303, 1303, "2F003"),
    (1304, 1305, "42000"),
    (1308, 1310, "42000"),
    (1311, 1311, "01000"),
    (1312, 1312, "0A000"),
    (1313, 1313, "42000"),
    (1314, 1314, "0A000"),
    (1315, 1316, "42000"),
    (1317, 1317, "70100"),
    (1318, 1320, "42000"),
    (1321, 1321, "2F005"),
    (1322, 1324, "42000"),
    (1325, 1326, "24000"),
    (1327, 1327, "42000"),
    (1329, 1329, "02000"),
    (1330, 1333, "42000"),
    (1335, 1336, "0A000"),
    (1337, 1338, "42000"),
    (1339, 1339, "20000"),
    (1365, 1365, "22012"),
    (1367, 1367, "22007"),
    (1370, 1370, "42000"),
    (1397, 1397, "XAE04"),
    (1398, 1398, "XAE05"),
    (1399, 1399, "XAE07"),
    (1400, 1400, "XAE09"),
    (1401, 1401, "XAE03"),
    (1402, 1402, "XA100"),
    (1403, 1403, "42000"),
    (1406, 1406, "22001"),
    (1407, 1407, "42000"),
    (1410, 1410, "42000"),
    (1413, 1414, "42000"),
    (1415, 1415, "0A000"),
    (1416, 1416, "22003"),
    (1425, 1427, "42000"),
    (1437, 1437, "42000"),
    (1439, 1439, "42000"),
    (1440, 1440, "XAE08"),
    (1441, 1441, "22008"),
    (1451, 1452, "23000"),
    (1453, 1453, "42000"),
    (1458, 1458, "42000"),
    (1460, 1461, "42000"),
    (1463, 1463, "42000"),
    (1557, 1557, "23000"),
    (1568, 1568, "25001"),
    (1582, 1584, "42000"),
    (1586, 1586, "23000"),
    (1613, 1613, "XA106"),
    (1614, 1614, "XA102"),
    (1630, 1630, "42000"),
    (1641, 1641, "42000"),
    (1642, 1642, "01000"),
    (1643, 1643, "02000"),
    (1645, 1645, "0K000"),
    (1687, 1687, "42000"),
    (1690, 1690, "22003"),
    (1698, 1698, "28000"),
    (1701, 1701, "42000"),
    (1758, 1758, "35000"),
    (1761, 1762, "23000"),
    (1792, 1792, "25006"),
    (1845, 1846, "0A000"),
    (1859, 1859, "23000"),
    (1873, 1873, "28000"),
    (1887, 1887, "0Z002"),
    (1903, 1903, "2201E"),
)

# SQLStateSQLExceptionTranslator: class codes
_STATE_CLASSES = (
    (("07", "21", "2A", "37", "42", "65"), "org.springframework.jdbc.BadSqlGrammarException"),
    (("01", "02", "22", "23", "27", "44"), "org.springframework.dao.DataIntegrityViolationException"),
    (("08", "53", "54", "57", "58"), "org.springframework.dao.DataAccessResourceFailureException"),
    (("JW", "JZ", "S1", "IK"), "org.springframework.dao.TransientDataAccessResourceException"),
    (("40", "61"), "org.springframework.dao.ConcurrencyFailureException"),
)

DAO = "org.springframework.dao."


@functools.cache
def module_jars() -> dict[str, str]:
    return json.loads(MODULES.read_text("utf-8")) if MODULES.exists() else {}


def xml_resource(stmt: Any) -> str:
    """What MappedStatement.getResource() returns for a statement of a mapper XML: the URL of
    the XML inside the module jar, as Spring's resource description prints it."""
    path = Path(stmt.file)
    parts = path.parts
    path = Path(*parts[parts.index(MAPPER_ROOT.name) + 1 :]) if MAPPER_ROOT.name in parts else path
    return f"URL [jar:file:{JAR}!/BOOT-INF/lib/{module_jars().get(path.as_posix(), '?')}!/mapper/{path.as_posix()}]"


def sql_state(errno: int, server_state: str | None) -> str | None:
    """The SQLSTATE Connector/J keeps: the server's, unless it is the generic HY000, then its own."""
    if server_state and server_state != "HY000":
        return server_state
    for low, high, state in _SQL99_RANGES:
        if low <= errno <= high:
            return state
    return "HY000"


TRUNCATION = "com.mysql.cj.jdbc.exceptions.MysqlDataTruncation"


def exception_class(state: str | None) -> str:
    """The exception SQLError.createSQLException builds for an SQLSTATE prefix.  An SQLSTATE of
    class 22 never gets there: NativeProtocol.checkErrorMessage raises a DataTruncationException
    for it, which SQLExceptionsMapping turns into MysqlDataTruncation."""
    if state:
        if state.startswith("22"):
            return TRUNCATION
        for prefix, name in (
            ("08", "java.sql.SQLNonTransientConnectionException"),
            ("23", "java.sql.SQLIntegrityConstraintViolationException"),
            ("42", "java.sql.SQLSyntaxErrorException"),
            ("40", "com.mysql.cj.jdbc.exceptions.MySQLTransactionRollbackException"),
        ):
            if state.startswith(prefix):
                return name
        if state.startswith("70100"):
            return "com.mysql.cj.jdbc.exceptions.MySQLQueryInterruptedException"
    return "java.sql.SQLException"


def fold(sql: str) -> str:
    """The SQL line of the ErrorContext: line breaks and tabs as spaces, no outer blanks."""
    return sql.replace("\n", " ").replace("\r", " ").replace("\t", " ").strip()


def persistence_text(cause: str, *, reading: bool, resource: str | None, statement_id: str, sql: str) -> str:
    """DefaultSqlSession's wrapper line and ErrorContext.toString(), as PersistenceException.getMessage()
    returns them.  ``statement_id`` is the parameter map's (``<statement>-Inline`` for an XML statement)
    and ``activity`` the last one recorded; the failure of a statement that reached the driver
    is always reported while setting parameters."""
    action = "querying" if reading else "updating"
    lines = ["", f"### Error {action} database.  Cause: {cause}"]
    if resource is not None:
        lines.append(f"### The error may exist in {resource}")
    if statement_id:
        lines.append(f"### The error may involve {statement_id}")
    lines.append("### The error occurred while setting parameters")
    lines.append(f"### SQL: {fold(sql)}")
    lines.append(f"### Cause: {cause}")
    return "\n".join(lines)


def spring(task: str, error: SqlError, reason: str, cause: str, exception: str) -> tuple[str, str]:
    """SQLErrorCodeSQLExceptionTranslator and its two fallbacks, then UncategorizedSQLException:
    the message of the DataAccessException and its class.  ``reason`` is what the driver's
    exception getMessage() returns and ``cause`` its toString()."""
    errno, state = error.errno, error.sqlstate
    if errno in BAD_GRAMMAR_CODES:
        grammar = "org.springframework.jdbc.BadSqlGrammarException"
        return f"{task}; bad SQL grammar []; nested exception is {cause}", grammar
    for codes, name in (
        (DUPLICATE_KEY_CODES, "DuplicateKeyException"),
        (INTEGRITY_CODES, "DataIntegrityViolationException"),
        (RESOURCE_FAILURE_CODES, "DataAccessResourceFailureException"),
        (LOCK_CODES, "CannotAcquireLockException"),
        (DEADLOCK_CODES, "DeadlockLoserDataAccessException"),
    ):
        if errno in codes:
            return f"{task}; {reason}; nested exception is {cause}", DAO + name

    # SQLExceptionSubclassTranslator: AbstractFallbackSQLExceptionTranslator.buildMessage with a
    # null SQL is the task, a semicolon and the driver's message
    built = f"{task}; {reason}; nested exception is {cause}"
    if exception.endswith("SQLTransactionRollbackException"):
        return built, DAO + "ConcurrencyFailureException"
    if exception.endswith("SQLNonTransientConnectionException"):
        return built, DAO + "DataAccessResourceFailureException"
    if exception.endswith(("SQLDataException", "SQLIntegrityConstraintViolationException")):
        return built, DAO + "DataIntegrityViolationException"
    if exception.endswith("SQLSyntaxErrorException"):
        grammar = "org.springframework.jdbc.BadSqlGrammarException"
        return f"{task}; bad SQL grammar [null]; nested exception is {cause}", grammar

    # SQLStateSQLExceptionTranslator: sql is null here, so buildMessage leaves the SQL bracket out
    if state:
        class_code = state[:2]
        for codes, name in _STATE_CLASSES:
            if class_code not in codes:
                continue
            if name.endswith("BadSqlGrammarException"):
                return f"{task}; bad SQL grammar [null]; nested exception is {cause}", name
            if "Timeout" in state:  # a timeout reads as its own class
                return f"{task}; {reason}; nested exception is {cause}", DAO + "QueryTimeoutException"
            return f"{task}; {reason}; nested exception is {cause}", name

    uncategorized = (
        f"{task}; uncategorized SQLException; SQL state [{state}]; error code [{errno}]; {reason}"
        f"; nested exception is {cause}"
    )
    return uncategorized, "org.springframework.jdbc.UncategorizedSQLException"


def translate(
    stmt: Any,
    sql: str,
    error: SqlError,
    *,
    reading: bool,
    statement_id: str | None = None,
    resource: str | None = None,
) -> tuple[str, str]:
    """A statement that failed in the driver: the DataAccessException mybatis-spring ends with.
    ``statement_id`` and ``resource`` replace the statement's own when the failed call was another
    statement derived from it (PageHelper's count)."""
    state = sql_state(error.errno, error.sqlstate)
    exception = exception_class(state)
    reason = f"Data truncation: {error.message}" if exception == TRUNCATION else error.message
    cause = f"{exception}: {reason}"
    text = persistence_text(
        cause,
        reading=reading,
        resource=xml_resource(stmt) if resource is None else resource,
        statement_id=statement_id or parameter_map_id(stmt),
        sql=sql,
    )
    return spring(text + "\n", error, reason, cause, exception)


def parameter_map_id(stmt: Any) -> str:
    """ErrorContext.object(): the statement's parameter map.  A statement with a parameterType
    gets an inline map named after it, one without any is the configuration's defaultParameterMap,
    and a parameterMap attribute names the map."""
    attrs = stmt.node.attrs
    if "parameterMap" in attrs:
        return f"{stmt.namespace}.{attrs['parameterMap']}"
    if "parameterType" in attrs:
        return f"{stmt.namespace}.{stmt.id}-Inline"
    return "defaultParameterMap"


def wall_violation(
    stmt: Any, sql: str, violation: str, *, reading: bool, statement_id: str | None = None
) -> tuple[str, str]:
    """Druid's wall filter refuses a statement while MyBatis prepares it, so the ErrorContext still
    names the statement and the activity it was started with.  Spring, with no SQLSTATE to go by,
    calls the SQLException uncategorized."""
    from fastbee.mybatis import wall

    message, code = wall.exception_message(violation, sql)
    cause = f"java.sql.SQLException: {message}"
    action = "querying" if reading else "updating"
    lines = [
        "",
        f"### Error {action} database.  Cause: {cause}",
        f"### The error may exist in {xml_resource(stmt)}",
        f"### The error may involve {statement_id or f'{stmt.namespace}.{stmt.id}'}",
        f"### The error occurred while executing {'a query' if reading else 'an update'}",
        f"### SQL: {fold(sql)}",
        f"### Cause: {cause}",
    ]
    text = "\n".join(lines) + "\n"
    return (
        f"{text}; uncategorized SQLException; SQL state [null]; error code [{code}]; {message}"
        f"; nested exception is {cause}"
    ), "org.springframework.jdbc.UncategorizedSQLException"


def system(exception: str, message: str) -> tuple[str, str]:
    """A PersistenceException without an SQLException inside: mybatis-spring's MyBatisSystemException."""
    return f"nested exception is {exception}: {message}", "org.mybatis.spring.MyBatisSystemException"
