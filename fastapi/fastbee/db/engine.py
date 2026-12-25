"""The master MySQL datasource, the twin of Druid's ``master`` in application-dev.yml.

- Pool: initial 5, min idle 10, max active 20, max wait 60000 ms — so SQLAlchemy
  gets ``pool_size=20, max_overflow=0, pool_timeout=60``; Druid's idle
  ``SELECT 1`` validation maps to ``pool_pre_ping``.
- Outside a transaction every statement runs on a pooled connection that commits
  right after it executes (Druid runs the pool with autocommit on).
- ``transaction()`` binds one connection to the thread: every statement inside
  shares it and commits or rolls back together. A nested ``transaction()`` joins
  the outer one, like Spring's REQUIRED propagation.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from fastbee.db.druid_console import STATS

SETTINGS: dict[str, Any] = {
    "host": os.environ.get("FASTBEE_DB_HOST", "localhost"),
    "port": int(os.environ.get("FASTBEE_DB_PORT", "3308")),
    "user": os.environ.get("FASTBEE_DB_USER", "root"),
    "password": os.environ.get("FASTBEE_DB_PASSWORD", "fastbee"),
    # The dev JDBC url points at `fastbee`; tests and conformance runs reconfigure this.
    "database": os.environ.get("FASTBEE_DB_NAME", "fastbee"),
}

_engine: Engine | None = None
_local = threading.local()


class Result(NamedTuple):
    """A materialized statement result; safe to read after the connection went back."""

    rows: list[
        dict[str, Any]
    ]  # one dict per row, keyed by column label; of a repeated label, the first column's value
    rowcount: int
    lastrowid: int | None
    columns: dict[str, tuple[int, int, int]] = {}  # label -> (MySQL type code, fraction digits, display size)


class SqlError(Exception):
    """A failed statement as Connector/J hands it to MyBatis: the vendor code, the server's
    message and the SQLSTATE the driver keeps (``fastbee/mybatis/sql_errors.py`` translates it)."""

    def __init__(self, errno: int, message: str, sqlstate: str | None):
        super().__init__(errno, message)
        self.errno = errno
        self.message = message
        self.sqlstate = sqlstate


def configure(**overrides: Any) -> None:
    """Change connection settings. Resets the pool; do it before the first statement."""
    SETTINGS.update(overrides)
    global _engine
    _engine = None


def engine() -> Engine:
    global _engine
    if _engine is None:
        url = (
            f"mysql+pymysql://{SETTINGS['user']}:{SETTINGS['password']}"
            f"@{SETTINGS['host']}:{SETTINGS['port']}/{SETTINGS['database']}?charset=utf8mb4"
        )
        _engine = create_engine(
            url,
            pool_size=20,
            max_overflow=0,
            pool_timeout=60,
            pool_pre_ping=True,
            pool_recycle=1800,
        )
        STATS.attach_pool(_engine)
    return _engine


def execute(sql: str, params: dict[str, Any] | None = None) -> Result:
    """Run one statement. On the transaction's connection when one is open, else
    on its own pooled connection committed immediately. Every statement the wall
    filter let through passes here, so this is where the console's SQL stats time it."""
    conn = getattr(_local, "conn", None)
    own = conn is None
    if own:
        conn = engine().connect()
    STATS.record_passed()
    started = time.perf_counter()
    try:
        result = conn.execute(text(sql), params or {})
        columns = _columns(result) if result.returns_rows else {}
        rows = _rows(result) if result.returns_rows else []
        rowcount = result.rowcount if isinstance(result.rowcount, int) else -1
        lastrowid = result.lastrowid if result.returns_rows is False else None
        if own:
            conn.commit()
        STATS.record_sql(sql, (time.perf_counter() - started) * 1000, error=False)
        return Result(rows, rowcount, lastrowid, columns)
    except DBAPIError as error:  # SQLAlchemy wraps the driver's exception; it carries the SQLSTATE
        errno, _, sqlstate = error.orig.args[0], error.orig.args[1:], getattr(error.orig, "sqlstate", None)
        STATS.record_sql(sql, (time.perf_counter() - started) * 1000, error=True)
        raise SqlError(int(errno), str(_[0]) if _ else "", sqlstate) from None
    finally:
        if own:
            conn.close()


def _columns(result: Any) -> dict[str, tuple[int, int, int]]:
    """The column types as the driver reports them: for a repeated label, the first column's."""
    cursor = getattr(result.context, "cursor", None)
    out: dict[str, tuple[int, int, int]] = {}
    for name, code, _, size, _, scale, _ in getattr(cursor, "description", None) or ():
        out.setdefault(name, (code, scale or 0, size or 0))
    return out


def _rows(result: Any) -> list[dict[str, Any]]:
    """The rows keyed by column label.  Two columns may carry one label (a join on dept_id); JDBC's
    ResultSet.getObject(label) reads the first of them, so the first one's value is kept."""
    keys = list(result.keys())
    if len(set(keys)) == len(keys):
        return [dict(zip(keys, values)) for values in result]
    out = []
    for values in result:
        row: dict[str, Any] = {}
        for key, value in zip(keys, values):
            row.setdefault(key, value)
        out.append(row)
    return out


@contextmanager
def transaction() -> Iterator[Any]:
    """Thread-bound transaction. Joins an open one; otherwise opens and owns one."""
    conn = getattr(_local, "conn", None)
    if conn is not None:  # Spring REQUIRED: join the outer transaction, follow its fate
        yield conn
        return
    conn = engine().connect()
    _local.conn = conn
    db_tx = conn.begin()
    try:
        yield conn
    except BaseException:
        db_tx.rollback()
        raise
    else:
        db_tx.commit()
    finally:
        _local.conn = None
        conn.close()
