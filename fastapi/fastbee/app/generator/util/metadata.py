"""org.anyline.proxy.ServiceProxy.metadata(): the database's own tables and columns.

The Java backend reads them through anyline, which asks ``information_schema``.  These are the
same two queries over the port's connection: ``SELECT * FROM information_schema.TABLES WHERE
TABLE_SCHEMA = ? AND TABLE_TYPE = 'BASE TABLE'`` and ``SELECT * FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = ? AND TABLE_NAME LIKE ? ORDER BY TABLE_NAME, ORDINAL_POSITION`` (see the
oracle's log and tests/fixtures/gen).  A table is ``name``, ``comment``, ``create_time`` and
``update_time``; a column is ``name``, ``comment``, ``type_name`` (DATA_TYPE), ``position``,
``nullable`` (1 when nullable), ``primary_key`` and ``auto_increment`` (anyline leaves it at 0
unless EXTRA says so, never -1)."""

from __future__ import annotations

from collections import OrderedDict

from fastbee.db import engine as db


def tables() -> OrderedDict[str, dict]:
    result = db.execute(
        "SELECT TABLE_NAME AS name, TABLE_COMMENT AS comment, CREATE_TIME AS create_time, UPDATE_TIME AS update_time "
        "FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
        "ORDER BY TABLE_NAME"
    )
    return OrderedDict((row["name"], row) for row in result.rows)


def columns(table_name: str) -> OrderedDict[str, dict]:
    result = db.execute(
        "SELECT COLUMN_NAME AS name, COLUMN_COMMENT AS comment, DATA_TYPE AS type_name, "
        "ORDINAL_POSITION AS position, CASE IS_NULLABLE WHEN 'YES' THEN 1 ELSE 0 END AS nullable, "
        "CASE COLUMN_KEY WHEN 'PRI' THEN 1 ELSE 0 END AS primary_key, "
        "CASE WHEN EXTRA LIKE '%auto_increment%' THEN 1 ELSE 0 END AS auto_increment "
        "FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE :name "
        "ORDER BY TABLE_NAME ASC, ORDINAL_POSITION ASC",
        {"name": table_name},
    )
    return OrderedDict((row["name"], row) for row in result.rows)
