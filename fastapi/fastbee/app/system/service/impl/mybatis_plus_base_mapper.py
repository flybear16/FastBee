"""com.baomidou.mybatisplus: the BaseMapper methods the two translate services call, over the
port's connection.  MyBatis-Plus builds these statements from the entity's fields (there is no
XML for them on the Java side either): the column list follows the entity's field order, only
non-null fields are written, and a selectPage runs the count query first, then the page query
with a MySQL ``LIMIT offset, size``.
"""

from __future__ import annotations

import re
from typing import Any

from fastbee.db import engine as db
from fastbee.web.errors import JavaError

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def column_of(name: str) -> str:
    """A Java property to its column: camelCase to lower underscore."""
    return _CAMEL.sub("_", name).lower()


class MPPage:
    """com.baomidou.mybatisplus.extension.plugins.pagination.Page: the records and the total the
    service reads; the rest of the metadata the controller never touches."""

    def __init__(self, current: int, size: int):
        self.current = current
        self.size = size
        self.records: list = []
        self.total = 0

    def getRecords(self) -> list:  # noqa: N802
        return self.records

    def getTotal(self) -> int:  # noqa: N802
        return self.total


class LambdaQueryWrapper:
    """com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper: the conditions appended
    while the guard holds; they join with AND inside one pair of parentheses."""

    def __init__(self) -> None:
        self.conditions: list[tuple[str, tuple]] = []

    def eq(self, condition: bool, column: str, value: Any) -> "LambdaQueryWrapper":
        if condition:
            self.conditions.append(("eq", (column, value)))
        return self

    def like(self, condition: bool, column: str, value: Any) -> "LambdaQueryWrapper":
        if condition:
            self.conditions.append(("like", (column, value)))
        return self

    def between(self, condition: bool, column: str, low: Any, high: Any) -> "LambdaQueryWrapper":
        if condition:
            self.conditions.append(("between", (column, low, high)))
        return self

    def in_(self, column: str, values: Any) -> "LambdaQueryWrapper":
        """Java's .in(column, values); Python cannot spell `in` as a def."""
        self.conditions.append(("in", (column, list(values))))
        return self

    def _sql(self) -> tuple[str, dict[str, Any]]:
        """The `WHERE (...)` body and its bindings."""
        parts: list[str] = []
        params: dict[str, Any] = {}
        index = 0
        for kind, arguments in self.conditions:
            if kind == "eq":
                column, value = arguments
                params[f"p{index}"] = value
                parts.append(f"{column} = :p{index}")
                index += 1
            elif kind == "like":
                column, value = arguments
                params[f"p{index}"] = f"%{value}%"
                parts.append(f"{column} LIKE :p{index}")
                index += 1
            elif kind == "between":
                column, low, high = arguments
                params[f"p{index}"] = low
                params[f"p{index + 1}"] = high
                parts.append(f"{column} BETWEEN :p{index} AND :p{index + 1}")
                index += 2
            else:
                column, values = arguments
                marks = []
                for value in values:
                    params[f"p{index}"] = value
                    marks.append(f":p{index}")
                    index += 1
                parts.append(f"{column} IN ({', '.join(marks)})")
        return " AND ".join(parts), params


class BaseMapper:
    """BaseMapper<T> over one table, driven by the entity bean's fields (the ones MP maps:
    PageEntity's pageNum, pageSize and params are @TableField(exist = false)).  ``namespace`` is
    the Java mapper interface, whose name the error texts carry."""

    def __init__(self, table: str, bean_class: type, namespace: str):
        self.table = table
        self.bean_class = bean_class
        self.namespace = namespace
        # the mapped fields, declaration order, with their columns
        self.columns: list[tuple[str, str]] = [
            (field.name, column_of(field.name))
            for field in bean_class.all_fields()
            if not field.derived
            and field.name not in ("pageNum", "pageSize", "params", "searchValue")
        ]

    # ---------------------------------------------------------------- reads

    def _select(self) -> str:
        return f"SELECT {', '.join(column for _, column in self.columns)} FROM {self.table}"

    def _where(self, wrapper: LambdaQueryWrapper | None) -> tuple[str, dict[str, Any]]:
        if wrapper is None:
            return "", {}
        body, params = wrapper._sql()
        return f" WHERE ({body})" if body else "", params

    def _bean(self, row: dict) -> Any:
        bean = self.bean_class()
        for name, column in self.columns:
            setattr(bean, name, row.get(column))
        return bean

    def selectById(self, id: Any) -> Any:  # noqa: A002
        result = db.execute(f"{self._select()} WHERE id = :id", {"id": id})
        return self._bean(result.rows[0]) if result.rows else None

    def selectOne(self, wrapper: LambdaQueryWrapper) -> Any:
        where, params = self._where(wrapper)
        result = db.execute(f"{self._select()}{where}", params)
        if len(result.rows) > 1:  # MP: "One record is expected, but the query result is multiple records"
            raise ValueError("One record is expected, but the query result is multiple records")
        return self._bean(result.rows[0]) if result.rows else None

    def selectList(self, wrapper: LambdaQueryWrapper | None = None) -> list:
        where, params = self._where(wrapper)
        result = db.execute(f"{self._select()}{where}", params)
        return [self._bean(row) for row in result.rows]

    def selectPage(self, page: MPPage, wrapper: LambdaQueryWrapper) -> MPPage:
        where, params = self._where(wrapper)
        count = db.execute(f"SELECT COUNT(*) AS total FROM {self.table}{where}", params)
        page.total = int(count.rows[0]["total"]) if count.rows else 0
        if page.total == 0:
            page.records = []
            return page
        offset = (page.current - 1) * page.size
        result = db.execute(
            f"{self._select()}{where} LIMIT :limit_offset,:limit_size",
            {**params, "limit_offset": offset, "limit_size": page.size},
        )
        page.records = [self._bean(row) for row in result.rows]
        return page

    # ---------------------------------------------------------------- writes

    def insert(self, bean: Any) -> int:
        names, marks, params = [], [], {}
        index = 0
        for name, column in self.columns:
            value = getattr(bean, name, None)
            if value is None:  # the NOT_NULL field strategy
                continue
            names.append(column)
            params[f"p{index}"] = value
            marks.append(f":p{index}")
            index += 1
        if not names:
            return db.execute(f"INSERT INTO {self.table} () VALUES ()").rowcount
        result = db.execute(
            f"INSERT INTO {self.table} ({', '.join(names)}) VALUES ({', '.join(marks)})", params
        )
        if result.lastrowid:
            bean.id = result.lastrowid
        return result.rowcount

    def updateById(self, bean: Any) -> int:
        sets, params = [], {}
        index = 0
        for name, column in self.columns:
            value = getattr(bean, name, None)
            if value is None:  # the NOT_NULL field strategy
                continue
            params[f"p{index}"] = value
            sets.append(f"{column} = :p{index}")
            index += 1
        if not sets:
            # MP renders UPDATE <table>    WHERE id=? and the druid wall refuses it while MyBatis
            # prepares the statement, before MySQL sees it
            raise JavaError(*self._wall_refusal(f"UPDATE {self.table}    WHERE id=?"))
        params["where_id"] = bean.id
        return db.execute(
            f"UPDATE {self.table} SET {', '.join(sets)} WHERE id = :where_id", params
        ).rowcount

    def _wall_refusal(self, sql: str) -> tuple[str, str]:
        """sql_errors.wall_violation for a statement built in the mapper interface: MyBatis's
        ErrorContext names the interface's source with a best guess, no mapper XML."""
        from fastbee.mybatis import sql_errors, wall

        violation = wall.violation(sql)
        from fastbee.db import druid_console

        druid_console.STATS.record_refusal(sql)
        message, code = wall.exception_message(violation, sql)
        cause = f"java.sql.SQLException: {message}"
        resource = self.namespace.replace(".", "/") + ".java (best guess)"
        lines = [
            "",
            f"### Error updating database.  Cause: {cause}",
            f"### The error may exist in {resource}",
            f"### The error may involve {self.namespace}.updateById",
            "### The error occurred while executing an update",
            f"### SQL: {sql_errors.fold(sql)}",
            f"### Cause: {cause}",
        ]
        text = "\n".join(lines) + "\n"
        return (
            f"{text}; uncategorized SQLException; SQL state [null]; error code [{code}]; {message}"
            f"; nested exception is {cause}",
            "org.springframework.jdbc.UncategorizedSQLException",
        )

    def deleteBatchIds(self, ids: Any) -> int:
        ids = list(ids)
        if not ids:
            return 0
        params = {f"p{index}": value for index, value in enumerate(ids)}
        marks = ", ".join(f":p{index}" for index in range(len(ids)))
        return db.execute(f"DELETE FROM {self.table} WHERE id IN ({marks})", params).rowcount

    def delete(self, wrapper: LambdaQueryWrapper) -> int:
        where, params = self._where(wrapper)
        if not where:
            return 0
        return db.execute(f"DELETE FROM {self.table}{where}", params).rowcount
