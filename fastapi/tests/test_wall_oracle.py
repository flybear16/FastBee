"""Before MySQL sees a statement, Druid 1.2.23's wall filter judges it (fastbee.mybatis.wall).

The oracle is WallOracle.java, run with the local JDK 8 and the jars FastBee bundles, configured
as the backend's datasource is. Every mapper statement is rendered with null bindings and with
empty-list bindings, the shapes in which a dynamic statement loses its optional parts, beside
statements written for each rejection the port knows. The port must answer as the filter does: a
statement the filter passes may not be rejected, and a rejection must carry the filter's words.
"""

import base64

import pytest

from fastbee.mybatis import engine, loader, wall
from fastbee.mybatis.engine import _SLOT, _Scope
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

# statements the port does not judge. TDengine's SQL is not MySQL's; the two SysTranslate statements
# lose their ${} table name altogether with null bindings; and the last two lose a whole select list
# or an ORDER BY column, which no request's bindings produce.
NOT_JUDGED = {
    "TDDeviceLogMapper",
    "IotDbLogMapper",
    "SysTranslateMapper.insertSysTranslate",
    "SysTranslateMapper.selectSourceList",
    "ProtocolMapper.selectAll",
    "FunctionLogMapper.listHistory",
}

# statements as a mapper renders them when a request leaves their optional parts out
PROBES = [
    "update t where id = ?",
    "update t, u where id = ?",
    "update t join u on t.a = u.b where id = ?",
    "update t set where id = ?",
    "update sys_dept set ancestors =\n\t     \n\t    where dept_id in",
    "update t set a = ? where id in\n  \n and b = ?",
    "select a from t where id in\n  \n and b = ?",
    "delete from t where id in\n and b = ?",
    "select a from t where a = ? and b in\n  \n  or c = ?",
    "select a from t where a = ? and (b in\n  \n  and c = ?)",
    "update t set a = ? where a = ? and b in\n",
    "update t set",
    "update t set a",
    "update t set a =",
    "delete from t where",
    "select a from t where a = ? and\n",
    "select a from t where a = ? group by\n",
    "select a from t where a = ? and b like\n",
    "insert into t (a,b) values",
    "insert into t (a,b)\n  values\n",
    "insert into t values",
    "insert into iot_product_authorize (authorize_code,product_id,create_by,create_time,status)\n        values",
    # a WHERE that is true whatever the rows hold, at the top of the clause or of a side of its ORs
    "select a from t where\n 1 = 1\n",
    "select a from t where 1=1 and b = ?",
    "select a from t where b = ? or 1 = 1",
    "select a from t where b = ? and (1 = 1)",
    "update t set a = ? where 1 = 1",
    "delete from t where 1 = 1",
    "select a from t where a = a",
    "select a from t where a = ? and a = ?",
    "select a from t where a = ? and c = ?",
]


class NullRoot:
    """A bean whose every property is null."""

    def __getattr__(self, name):
        return None

    def __getitem__(self, name):
        return None


class ListRoot:
    """A bean whose every property is an empty list."""

    def __getattr__(self, name):
        return []

    def __getitem__(self, name):
        return []


def druid(sqls):
    """The filter's Violation message per statement, None where it passes."""
    lines = jdk_oracle.run(
        "WallOracle", b"".join(base64.b64encode(sql.encode()) + b"\n" for sql in sqls).decode()
    ).splitlines()
    assert len(lines) == len(sqls)
    verdicts = []
    for line in lines:
        if line == "OK":
            verdicts.append(None)
        elif line.startswith("THROWS"):
            pytest.fail(f"the filter itself failed on a statement: {line}")
        else:
            verdicts.append(base64.b64decode(line).decode().rsplit(" [", 1)[0])
    return verdicts


def rendered():
    """(statement id, binding, SQL text) for every mapper statement under both bindings."""
    rows = []
    for stmt in loader.all_statements():
        for label, root in (("null", NullRoot()), ("list", ListRoot())):
            scope = _Scope(root)
            try:
                pieces = engine._emit_pieces(stmt.node, scope, engine._Out(scope))
            except Exception:  # a test on the root's class that null bindings cannot answer
                continue
            sql = _SLOT.sub("?", " ".join(pieces).strip())
            rows.append((f"{stmt.namespace.split('.')[-1]}.{stmt.id}", label, sql))
    return rows


def test_no_rendering_is_rejected_that_the_filter_passes():
    sqls = [sql for _, _, sql in rendered()]
    assert len(set(sqls)) > 600
    for sql, verdict in zip(sqls, druid(sqls)):
        mine = wall.violation(sql)
        if mine is not None:
            assert verdict is not None, f"{sql!r}: the port rejects what the filter passes"


def test_every_other_rendering_is_judged_as_the_filter_judges_it():
    judged = lambda name: not any(name == skip or name.startswith(skip + ".") for skip in NOT_JUDGED)  # noqa: E731
    rows = [row for row in rendered() if judged(row[0])]
    assert len(rows) > 800
    for (name, label, sql), verdict in zip(rows, druid([sql for _, _, sql in rows])):
        assert wall.violation(sql) == verdict, f"{name} with {label} bindings: {sql!r}"


def test_each_rejection_carries_the_filters_words():
    for sql, verdict in zip(PROBES, druid(PROBES)):
        assert wall.violation(sql) == verdict, sql
    # and the SQLException is the filter's: the violation's code, none for a syntax error
    for sql in ("select a from t where\n 1 = 1\n", "update t set where id = ?"):
        message, code = wall.exception_message(wall.violation(sql), sql)
        assert code == (2100 if "alway true" in message else 0)
        assert message.startswith(wall.PREFIX) and message.endswith(" : " + sql)
