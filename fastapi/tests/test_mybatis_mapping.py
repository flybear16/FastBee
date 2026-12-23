"""How rows become beans: DefaultResultSetHandler's rules, on rows built by hand.

The settings are the backend's (mybatis-config.xml): autoMappingBehavior=FULL, mapUnderscoreToCamelCase,
callSettersOnNulls off.  The source of each rule is MyBatis 3.5.10's DefaultResultSetHandler;
docs/baseline/authed.json holds the Java backend's own output of these cases (GET /getInfo,
GET /system/user/list).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from fastbee.app import aliases
from fastbee.mybatis import engine, jdbc_types, loader
from fastbee.web.jackson import Field, JavaBean


def _statement(result_type: str) -> loader.Statement:
    return loader.Statement("ns", "id", "select", None, "file", 0, result_type=result_type)


class Dept(JavaBean):
    __fields__ = (
        Field("deptId", "Long"),
        Field("parentId", "Long"),
        Field("deptName", "String"),
        Field("status", "String"),
        Field("email", "String"),
        Field("createBy", "String"),
        Field("params", "Map", dict),
    )


class Role(JavaBean):
    __fields__ = (
        Field("roleId", "Long"),
        Field("roleKey", "String"),
        Field("status", "String"),
        Field("remark", "String"),
        Field("flag", "boolean", False),
    )


class User(JavaBean):
    __fields__ = (
        Field("userId", "Long"),
        Field("deptId", "Long"),
        Field("userName", "String"),
        Field("status", "String"),
        Field("remark", "String"),
        Field("roleId", "Long"),
        Field("dept", "Dept", None),
        Field("roles", "List<Role>", None),
        Field("params", "Map", dict),
        Field("password", "String", None, include="non_null"),
    )


@pytest.fixture(autouse=True)
def names():
    """The beans by alias, only for these tests."""
    before = aliases._index
    aliases._index = {"MapDept": Dept, "MapRole": Role, "MapUser": User}
    yield
    aliases._index = before


def result_map(kind: str = "both") -> loader.ResultMap:
    dept = loader.ResultMap(
        "deptResult",
        "MapDept",
        [
            ("result", "deptId", "dept_id"),
            ("result", "parentId", "parent_id"),
            ("result", "deptName", "dept_name"),
            ("result", "status", "dept_status"),
        ],
    )
    role = loader.ResultMap(
        "roleResult",
        "MapRole",
        [("id", "roleId", "role_id"), ("result", "roleKey", "role_key"), ("result", "status", "role_status")],
    )
    user = loader.ResultMap(
        "userResult",
        "MapUser",
        [
            ("id", "userId", "user_id"),
            ("result", "deptId", "dept_id"),
            ("result", "userName", "user_name"),
            ("result", "status", "status"),
        ],
    )
    if kind in ("both", "dept"):
        user.nested.append(("dept", dept, "association"))
    if kind in ("both", "roles"):
        user.nested.append(("roles", role, "collection"))
    user.finalize()
    return user


def mapped(rows: list[dict], rmap: loader.ResultMap) -> list:
    return engine._map_result_map(rows, rmap, engine._Columns(rows[0] if rows else None, {}))


def row(**values) -> dict:
    base = {
        "user_id": 1,
        "dept_id": 103,
        "user_name": "admin",
        "status": "0",
        "remark": "管理员",
        "create_by": "admin",
        "email": "a@b.c",
        "del_flag": "0",
        "dept_id_1": 103,
        "parent_id": 0,
        "dept_name": "研发部门",
        "dept_status": "0",
        "role_id": None,
        "role_key": None,
        "role_status": None,
    }
    base.update(values)
    return base


def test_auto_mapping_fills_the_nested_map_with_the_parents_columns():
    """A nested result map's own mapped columns are the only ones it skips: the user's create_by,
    email and del_flag land on the dept, as the Java backend's /getInfo shows."""
    (user,) = mapped([row()], result_map("dept"))
    assert (user.dept.deptId, user.dept.deptName, user.dept.status) == (
        103,
        "研发部门",
        "0",
    )  # explicit mappings win
    assert (user.dept.email, user.dept.createBy) == ("a@b.c", "admin")
    assert (
        not hasattr(user.dept, "delFlag") or getattr(user.dept, "delFlag", None) is None
    )  # SysDept here has no delFlag
    assert (user.userId, user.userName, user.status) == (1, "admin", "0")
    assert user.remark == "管理员"  # auto-mapped on the root
    assert user.params == {}  # Map has no type handler: never auto-mapped
    assert user.roles is None  # this result map has no collection


def test_the_root_auto_maps_a_column_its_nested_map_claims():
    (user,) = mapped([row(role_id=2)], result_map("dept"))
    assert user.roleId == 2  # role_id is not mapped by the root map, so FULL maps it on the root


def test_a_property_the_nested_map_maps_is_not_auto_mapped_when_its_column_is_absent():
    """/system/user/list selects u.status and no d.status: the dept maps status from dept_status, so
    the user's status column is skipped on the dept and its status stays unset."""
    rows = [row()]
    del rows[0]["dept_status"]
    (user,) = mapped(rows, result_map("dept"))
    assert not hasattr(user.dept, "status") or getattr(user.dept, "status", None) is None
    assert user.status == "0"


def test_rows_of_one_key_are_one_object_and_each_nested_key_one_nested_object():
    rows = [
        row(role_id=2, role_key="common"),
        row(role_id=1, role_key="admin"),
        row(role_id=1, role_key="admin"),
    ]
    users = mapped(rows, result_map("both"))
    assert len(users) == 1
    user = users[0]
    assert user.dept is not None and user.dept.deptName == "研发部门"
    assert [(role.roleId, role.roleKey, role.remark, role.flag) for role in user.roles] == [
        (2, "common", "管理员", False),
        (1, "admin", "管理员", False),
    ]


def test_two_roots_keep_their_own_nested_objects():
    rows = [row(user_id=1, role_id=1), row(user_id=2, role_id=None), row(user_id=1, role_id=1)]
    users = mapped(rows, result_map("both"))
    assert [user.userId for user in users] == [1, 2]
    assert len(users[0].roles) == 1
    # no role columns on this row: the key is NULL, the user's columns still auto-map into a role
    assert [
        (role.roleId, role.createBy if hasattr(role, "createBy") else None) for role in users[1].roles
    ] == [(None, None)]


def test_null_never_reaches_a_setter():
    (user,) = mapped([row(remark=None, dept_id=None, dept_name=None, dept_status=None)], result_map("dept"))
    assert user.remark is None  # the bean's own default
    assert user.deptId is None
    # the dept object is still built: create_by, not a mapped dept column, was found
    assert (user.dept.deptId, user.dept.deptName, user.dept.createBy) == (None, None, "admin")


def test_a_row_with_nothing_in_it_is_none_and_stays_in_the_list():
    empty = {key: None for key in row()}
    users = mapped([empty, row()], result_map())
    assert users[0] is None and users[1].userId == 1


def test_a_collection_property_is_created_even_where_nothing_links_to_it():
    """instantiateCollectionPropertyIfAppropriate runs before the nested object is read."""
    (user,) = mapped([row()], result_map("both"))
    assert user.roles == [] or isinstance(user.roles, list)


def test_result_type_map_drops_the_null_columns_and_reads_each_column_as_object():
    (mapped,) = engine.map_rows([{"a": 1, "b": None, "c": "", "d": "x"}], _statement("java.util.Map"))
    assert mapped == {"a": 1, "c": "", "d": "x"}
    types = {"a": (1, 0, 1), "c": (246, 2, 12), "when": (12, 0, 19)}  # TINYINT(1), DECIMAL(10,2), DATETIME
    (mapped,) = engine.map_rows(
        [{"a": 1, "c": Decimal("0.00"), "when": dt.datetime(2021, 12, 15, 21, 36, 18)}],
        _statement("java.util.Map"),
        types,
    )
    assert mapped == {
        "a": True,
        "c": Decimal("0.00"),
        "when": dt.datetime(2021, 12, 15, 21, 36, 18),
    }  # a Boolean, a BigDecimal, a LocalDateTime


def test_result_type_scalars_read_with_their_own_getter():
    assert engine.map_rows([{"n": 6}], _statement("String")) == ["6"]
    assert engine.map_rows([{"n": "6"}], _statement("int")) == [6]
    assert engine.map_rows([{"n": ""}], _statement("Long")) == [0]
    assert engine.map_rows([{"n": None}], _statement("Long")) == [None]
    with pytest.raises(jdbc_types.JdbcError):
        engine.map_rows([{"n": "x"}], _statement("java.lang.Integer"))


def test_result_type_bean_keeps_nothing_from_an_empty_row():
    rows = [{"user_id": None}, {"user_id": 5, "nothing_else": 1}]
    assert engine._auto_map(rows, User, engine._Columns(rows[0], {})) == [None, User(userId=5)]


def test_a_column_of_another_case_still_maps():
    (user,) = mapped([row().copy() | {"USER_NAME": "x"}], result_map())
