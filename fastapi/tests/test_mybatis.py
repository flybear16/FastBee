"""Data-access layer conformance: mapper XML semantics, PageHelper SQL, transactions.

The reference is the running Java backend: docs/notes/runtime-observations.md
records the exact count and paged SQL it logs for a paged ``GET /system/user/list``,
and data-access-anatomy.md censuses the statements this engine must load (500 Java ones with the port's own MyBatis-Plus `insert`, plus 10 python-only firmware/alert-log statements).
Runs against the ``fastbee_engine_test`` copy of the seed, restored first through
tools/dbkit.py; the development databases are never touched.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.requests import Request

from fastbee.app import aliases
from fastbee.db import engine as db_engine
from fastbee.mybatis import engine, loader, ognl, pagehelper
from fastbee.mybatis.tx import transactional
from fastbee.web.context import request_scope
from fastbee.web.jackson import Field, JavaBean

PROJECT = Path(__file__).resolve().parents[1]
USER_MAPPER_XML = PROJECT / "fastbee/mapper_xml/system/SysUserMapper.xml"
NAMESPACE = "com.fastbee.system.mapper.SysUserMapper"


# ---------------------------------------------------------------- hand-made beans
# Stand-ins for the generated fastbee.app beans, mirroring the fields the XML maps.


class SysDept(JavaBean):
    __fields__ = (
        Field("deptId", "Long"),
        Field("parentId", "Long"),
        Field("ancestors", "String"),
        Field("deptName", "String"),
        Field("orderNum", "Integer"),
        Field("leader", "String"),
        Field("status", "String"),
        Field("params", "Map", dict),
    )


class SysRole(JavaBean):
    __fields__ = (
        Field("roleId", "Long"),
        Field("roleName", "String"),
        Field("roleKey", "String"),
        Field("roleSort", "Integer"),
        Field("dataScope", "String"),
        Field("status", "String"),
        Field("params", "Map", dict),
    )


class SysUser(JavaBean):
    __fields__ = (
        Field("userId", "Long"),
        Field("deptId", "Long"),
        Field("userName", "String"),
        Field("nickName", "String"),
        Field("email", "String"),
        Field("phonenumber", "String"),
        Field("sex", "String"),
        Field("status", "String"),
        Field("avatar", "String"),
        Field("password", "String"),
        Field("delFlag", "String"),
        Field("loginIp", "String"),
        Field("loginDate", "Long"),
        Field("createBy", "String"),
        Field("createTime", "Long"),
        Field("updateBy", "String"),
        Field("updateTime", "Long"),
        Field("remark", "String"),
        Field("language", "String"),
        Field("timeZone", "String"),
        Field("params", "Map", dict),
        Field("dept", "SysDept", None),
        Field("roles", "list", None),
    )


def _use_hand_bean(name: str, cls: type) -> None:
    """Register a stand-in only while the real generated bean has not landed."""
    try:
        aliases.resolve(name)
        return
    except (KeyError, ImportError, AttributeError):
        pass
    if not isinstance(aliases._index, dict):
        aliases._index = {}
    aliases._index.setdefault(name, cls)


@pytest.fixture(scope="session", autouse=True)
def engine_database():
    """(a) Restore the test database, then point the engine at it."""
    subprocess.run(
        [
            sys.executable,
            str(PROJECT / "tools/dbkit.py"),
            "restore",
            "--target",
            "fastbee_engine_test",
            "--from",
            str(PROJECT / "snapshots/seed.sql.gz"),
        ],
        check=True,
    )
    db_engine.configure(database="fastbee_engine_test")
    for name, cls in {"SysUser": SysUser, "SysDept": SysDept, "SysRole": SysRole}.items():
        _use_hand_bean(name, cls)
    yield


@pytest.fixture(autouse=True)
def clean_thread_state():
    yield
    pagehelper.clearPage()


def make_request(query: str) -> Request:
    return Request(
        {"type": "http", "method": "GET", "path": "/test", "headers": [], "query_string": query.encode()}
    )


def user_mapper() -> engine.MapperProxy:
    return engine.namespace(NAMESPACE)


def bind_values(sql: str, values: tuple) -> str:
    """The JDBC log line after binding: each ? replaced by its value."""
    parts = sql.split("?")
    out = parts[0]
    for value, tail in zip(values, parts[1:]):
        out += str(value) + tail
    return out


# ---------------------------------------------------------------- (b) selectUserList


def test_render_matches_the_java_log() -> None:
    """The SQL text equals the logged line, with the column list taken from the XML."""
    xml = USER_MAPPER_XML.read_text(encoding="utf-8")
    column_list = re.search(
        r'<select id="selectUserList"[^>]*>\s*(select .*? from sys_user u)', xml, re.DOTALL
    ).group(1)
    expected = (
        " ".join(column_list.split())
        + " left join sys_dept d on u.dept_id = d.dept_id"
        + " where u.del_flag = '0'"
        + " AND u.user_name like concat('%', ?, '%')"
    )
    rendered = user_mapper().selectUserList.render(SysUser(userName="a"))
    assert rendered.jdbc_sql == expected
    assert rendered.values == ("a",)


def test_paged_bound_parameters_are_the_filter_then_the_page_values() -> None:
    with request_scope(make_request("pageNum=2&pageSize=2")) as ctx:
        pagehelper.startPage()
        rows = user_mapper().selectUserList(SysUser(userName="a"))
        assert rows.total == 6  # like %a% matches every seeded user_name
        _count_sql, count_params = ctx.statements[0]
        page_sql, page_params = ctx.statements[1]
        assert count_params == ("a",)
        assert page_params == ("a", 2, 2)
        assert page_sql.endswith("LIMIT ?,?")
        assert bind_values(page_sql, page_params).endswith("LIMIT 2,2")


def test_no_filters_returns_six_rows() -> None:
    rows = user_mapper().selectUserList(SysUser())
    assert len(rows) == 6
    assert rows.total == 6
    names = {row.userName for row in rows}
    assert "admin" in names
    # the association maps the joined dept.  The statement does not join the roles, but the
    # result map declares the collection: it is created, and auto-mapping (FULL) fills it with one
    # role made of the user's own columns that fit a SysRole — what the Java backend returns too
    admin = next(row for row in rows if row.userName == "admin")
    assert admin.dept.deptName == "研发部门"
    assert [(role.roleId, role.roleKey, role.createBy, role.delFlag) for role in admin.roles] == [
        (None, None, "admin", "0")
    ]
    assert admin.userId == 1


def test_single_object_select_returns_none_without_a_row() -> None:
    assert user_mapper().selectUserByUserName("nobody-here") is None
    found = user_mapper().selectUserByUserName("admin")
    assert found.userName == "admin"  # one bean, whichever SysUser the aliases resolve to
    assert found.roles  # the join rows grouped into one bean with one role
    assert found.roles[0].roleKey == "admin"


# ---------------------------------------------------------------- (c) PageHelper


def test_count_sql_spaces_the_commas_of_expression_lists() -> None:
    """PageHelper counts over the statement jsqlparser reprints, and jsqlparser joins the
    expressions of a list (a function's arguments, an IN list) by ", " whatever the mapper XML
    wrote.  GET /iot/template/getPoints fails on a table the seed has not, so its error text
    shows the count query: this is where the difference showed."""
    assert pagehelper.count_sql(
        "select m.* from iot_var_temp t inner join iot_things_model_template m"
        " on concat(s.device_temp_id,'#',s.slave_addr) = m.temp_slave_id"
        " where t.template_id = ? and m.x in (1,2,3) and m.y = 'a,b' and m.z = 'it''s, here'"
    ) == (
        "SELECT count(0) FROM iot_var_temp t INNER JOIN iot_things_model_template m"
        " ON concat(s.device_temp_id, '#', s.slave_addr) = m.temp_slave_id"
        " WHERE t.template_id = ? AND m.x IN (1, 2, 3) AND m.y = 'a,b' AND m.z = 'it''s, here'"
    )


def test_count_sql_is_exactly_the_logged_text() -> None:
    with request_scope(make_request("pageNum=2&pageSize=2")) as ctx:
        pagehelper.startPage()
        rows = user_mapper().selectUserList(SysUser())
        assert rows.total == 6
        assert len(rows) == 2
        count_sql, count_params = ctx.statements[0]
        assert count_sql == (
            "SELECT count(0) FROM sys_user u LEFT JOIN sys_dept d "
            "ON u.dept_id = d.dept_id WHERE u.del_flag = '0'"
        )
        assert count_params == ()
        page_sql, page_params = ctx.statements[1]
        assert bind_values(page_sql, page_params).endswith("LIMIT 2,2")


def test_page_past_the_end_clamps_to_the_last_page() -> None:
    with request_scope(make_request("pageNum=9999&pageSize=2")) as ctx:
        pagehelper.startPage()
        rows = user_mapper().selectUserList(SysUser())
        assert rows.total == 6
        assert rows.page_num == 3
        assert len(rows) == 2
        assert bind_values(*ctx.statements[-1]).endswith("LIMIT 4,2")


def test_a_page_size_of_zero_counts_and_answers_no_rows() -> None:
    """pageSize=0 does not mean everything (pageSizeZero is not set): the count runs and LIMIT 0
    answers nothing, as the oracle does for /system/user/list?pageSize=0."""
    with request_scope(make_request("pageSize=0")) as ctx:
        pagehelper.startPage()
        rows = user_mapper().selectUserList(SysUser())
        assert (rows.total, len(rows)) == (6, 0)
        assert bind_values(*ctx.statements[-1]).endswith("LIMIT 0")


def test_order_by_column_is_converted_and_bound() -> None:
    with request_scope(make_request("orderByColumn=userName&isAsc=descending")) as ctx:
        pagehelper.startPage()
        rows = user_mapper().selectUserList(SysUser(userName="f"))
        assert rows.total == 5  # like %f% misses admin
        assert rows[0].userName == "fastbee-u2"  # desc
        page_sql, page_params = ctx.statements[-1]
        assert page_sql.endswith(" order by user_name desc LIMIT ?,?")
        assert page_params == ("f", 0, 10)


def test_order_by_injection_guard() -> None:
    with request_scope(make_request("orderByColumn=userName;drop")):
        with pytest.raises(pagehelper.SqlUtilError) as error:
            pagehelper.startPage()
        assert str(error.value) == "参数不符合规范，不能进行查询"


def test_startOrderBy_appends_the_order_without_a_count() -> None:
    with request_scope(make_request("orderByColumn=createTime&isAsc=descending")) as ctx:
        pagehelper.startOrderBy()
        rows = user_mapper().selectUserList(SysUser())
        assert len(rows) == 6
        assert len(ctx.statements) == 1  # no count query
        assert ctx.statements[0][0].endswith(" order by create_time desc")
        assert rows[0].userName == "fastbee-u2"  # the latest create_time on the seed


# ---------------------------------------------------------------- (d) load and render


def _xml_test_count() -> int:
    total = 0
    for file in loader.MAPPER_ROOT.rglob("*.xml"):
        total += len(re.findall(r"<(?:if|when|bind)[^>]*?\b(test|value)=", file.read_text(encoding="utf-8")))
    return total


def test_all_statements_load_and_every_test_compiles() -> None:
    statements = loader.all_statements()
    assert len(statements) == 510
    compiled = sum(1 for stmt in statements for node in stmt.node.walk() if node.compiled is not None)
    assert compiled == _xml_test_count()  # load compiles all of them, or refuses to start


def test_mapper_methods_with_param_annotations_bind_by_name() -> None:
    """``@Param("x")`` holds a parenthesis of its own: the parameter list is read to its matching
    close, so the names bind and a single-row select is known to return one row."""
    kinds = engine._parse_interface("com.fastbee.system.mapper.SysDictDataMapper")
    assert kinds["selectDictDataById"] == "one"
    assert kinds["_params:selectDictDataById"] == ["dictCode", "language"]
    assert kinds["selectDictDataByType"] == "list" and kinds["_params:selectDictDataByType"] == []
    rendered = engine.namespace("com.fastbee.system.mapper.SysDictDataMapper").selectDictDataById.render(
        1, "en-US"
    )
    assert list(rendered.values) == ["en-US", "en-US", 1]


def test_an_array_return_is_the_list_kind() -> None:
    """A Java ``String[]`` return is answered by selectList and converted (MapperMethod
    .executeForMany): every id of the script chain must arrive, not the first one alone."""
    kinds = engine._parse_interface("com.fastbee.iot.mapper.ScriptMapper")
    assert kinds["selectRuleScriptIdArray"] == "list"
    assert engine._parse_interface("com.fastbee.iot.mapper.DeviceMapper")["getDeviceNumsByProductId"] == "list"


def test_render_every_statement_with_an_empty_parameter_object(capsys) -> None:
    rendered, needs_property = 0, 0
    for stmt in loader.all_statements():
        try:
            result = engine.StatementCall(stmt).render()
            rendered += 1
            if result.missing:
                needs_property += 1
        except engine.RenderError:
            needs_property += 1
    capsys.readouterr()  # keep the report on stdout through -s
    print(
        f"\n510 statements: {rendered} render with an empty parameter object, "
        f"{needs_property} need a property the empty object lacks"
    )
    assert rendered == 411
    assert needs_property == 494


def test_ognl_cross_type_comparison_matches_ognl() -> None:
    assert ognl.java_equal(0, "")  # '' converts to 0
    assert (
        ognl.compile_expr("x != null and x != ''", "t")({"x": 0}) is False
    )  # 0 == '' -> the idiom excludes 0
    assert ognl.compile_expr("x != ''", "t")({"x": "abc"}) is True
    assert ognl.compile_expr("x == null || x == 0", "t")({"x": 0}) is True
    assert ognl.compile_expr("x != null and x.size > 0", "t")({"x": [1]}) is True
    assert ognl.compile_expr("x != null and x.length > 0", "t")({"x": ()}) is False
    assert ognl.compile_expr("1==1", "t")({}) is True
    assert ognl.compile_expr("flag", "t")({"flag": True}) is True
    assert ognl.compile_expr("p.beginTime != null", "t")({"p": {}}) is False  # missing dict key reads null
    # two Strings are text to OGNL: "0" is not '' (a post's status column is written), "10" sorts before "9"
    assert ognl.compile_expr("status != null and status != ''", "t")({"status": "0"}) is True
    assert ognl.compile_expr("status != null and status != ''", "t")({"status": ""}) is False
    assert ognl.compile_expr("a < b", "t")({"a": "10", "b": "9"}) is True
    assert ognl.compile_expr("a < b", "t")({"a": "10", "b": 9}) is False
    assert ognl.java_equal(True, 1) and not ognl.java_equal(True, "1")


# ---------------------------------------------------------------- (e) writes


def test_insert_with_use_generated_keys_writes_the_id_back() -> None:
    mapper = user_mapper()
    user = SysUser(userName="engine-test-user", nickName="engine-test", status="0")
    affected = mapper.insertUser(user)
    assert affected == 1
    assert user.userId and user.userId > 6  # the generated id landed on the bean
    fetched = mapper.selectUserByUserName("engine-test-user")
    assert fetched.userId == user.userId
    mapper.deleteUserByIds([user.userId])  # soft delete restores the seed state
    assert mapper.selectUserByUserName("engine-test-user") is None


def test_transaction_that_raises_leaves_no_row() -> None:
    mapper = user_mapper()

    @transactional
    def half_way() -> None:
        mapper.insertUser(SysUser(userName="engine-test-rollback", nickName="keep", status="0"))
        raise RuntimeError("rollback the whole sequence")

    with pytest.raises(RuntimeError):
        half_way()
    assert mapper.selectUserByUserName("engine-test-rollback") is None

    @transactional
    def completes() -> None:
        user = SysUser(userName="engine-test-commit", nickName="keep", status="0")
        mapper.insertUser(user)
        user2 = SysUser(userName="engine-test-commit-2", nickName="keep", status="0")
        mapper.insertUser(user2)

    completes()
    assert mapper.selectUserByUserName("engine-test-commit") is not None
    rows = user_mapper().selectUserList(SysUser(userName="engine-test"))
    mapper.deleteUserByIds([row.userId for row in rows])
    assert mapper.selectUserByUserName("engine-test-commit") is None


def test_statements_are_recorded_on_the_request_context() -> None:
    with request_scope(make_request("")) as ctx:
        user_mapper().selectUserList(SysUser(userName="admin"))
        assert len(ctx.statements) == 1
        sql, params = ctx.statements[0]
        assert "u.user_name like concat('%', ?, '%')" in sql
        assert params == ("admin",)


def test_a_param_map_read_of_a_name_it_does_not_hold_is_the_binding_exception() -> None:
    """``selectChannelWithCivilCodeAndLength`` tests ``parent_id`` in OGNL while its names are
    deviceSipId/parentId/length: MyBatis's ParamMap.get throws BindingException (and with it the
    channel tree route answers 500 once a device has channels)."""
    from fastbee.web.errors import JavaError

    mapper = engine.namespace("com.fastbee.sip.mapper.SipDeviceChannelMapper")
    with pytest.raises(JavaError) as caught:
        mapper.selectChannelWithCivilCodeAndLength.render("34020000001320000001", None, 6)
    assert caught.value.message == (
        "nested exception is org.apache.ibatis.binding.BindingException: Parameter 'parent_id' not found. "
        "Available parameters are [deviceSipId, length, param3, param1, parentId, param2]"
    )
    assert caught.value.java_class == "org.mybatis.spring.MyBatisSystemException"
