"""The online users monitor's own logic (com.fastbee.web.controller.monitor.SysUserOnlineController
and SysUserOnlineServiceImpl): which cached sessions the three filters keep, the reversal, and the
key forceLogout drops.  The cache is a stand-in holding LoginUser beans; the real one needs Redis."""

from __future__ import annotations

import json

import pytest

from fastbee.app.common.core.domain.entity.sys_dept import SysDept
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.core.domain.model.login_user import LoginUser
from fastbee.app.system.service.impl.sys_user_online_service_impl import SysUserOnlineServiceImpl
from fastbee.app.web.controller.monitor.sys_user_online_controller import SysUserOnlineController
from fastbee.web.jackson import dumps

ROW = {
    "tokenId": "a",
    "deptName": "研发部门",
    "userName": "admin",
    "ipaddr": "127.0.0.1",
    "loginLocation": "内网IP",
    "browser": "Unknown",
    "os": "Unknown",
    "loginTime": 1797759589238,
}


class FakeCache:
    def __init__(self, sessions: dict):
        self.sessions, self.deleted = sessions, []

    def keys(self, pattern: str) -> list:
        return [key for key in self.sessions if key.startswith(pattern.rstrip("*"))]

    def getCacheObject(self, key: str):
        return self.sessions.get(key)

    def deleteObject(self, key: str) -> bool:
        self.deleted.append(key)
        return self.sessions.pop(key, None) is not None


def session(token: str, name: str = "admin", ip: str = "127.0.0.1", with_user: bool = True) -> LoginUser:
    return LoginUser(
        userId=1,
        token=token,
        ipaddr=ip,
        loginLocation="内网IP",
        browser="Unknown",
        os="Unknown",
        loginTime=1797759589238,
        user=SysUser(userName=name, dept=SysDept(deptName="研发部门")) if with_user else None,
    )


def controller(sessions: dict) -> tuple[SysUserOnlineController, FakeCache]:
    cache = FakeCache(sessions)
    online = object.__new__(SysUserOnlineController)
    online.userOnlineService = SysUserOnlineServiceImpl()
    online.redisCache = cache
    return online, cache


def tokens(table) -> list:
    return [row.tokenId for row in table.rows]


def test_without_a_filter_every_session_is_listed_in_reverse_key_order_and_one_without_a_user_is_dropped():
    online, _ = controller(
        {
            "login_tokens:b": session("b"),
            "login_tokens:a": session("a"),
            "login_tokens:ghost": session("ghost", with_user=False),
        }
    )
    table = online.list(None, None)
    assert tokens(table) == ["a", "b"]  # the key order was b, a, ghost
    assert (table.total, table.code, table.msg) == (2, 200, "查询成功")
    assert json.loads(dumps(table.rows[0])) == ROW


def test_the_address_filter_keeps_the_sessions_from_that_address():
    online, _ = controller(
        {"login_tokens:a": session("a", ip="127.0.0.1"), "login_tokens:b": session("b", ip="10.0.0.8")}
    )
    assert tokens(online.list("10.0.0.8", None)) == ["b"]
    assert tokens(online.list("127.0.0.1", None)) == ["a"]
    assert tokens(online.list("10.0.0.9", None)) == []


def test_the_name_filter_reads_the_user():
    online, _ = controller(
        {
            "login_tokens:a": session("a", name="admin"),
            "login_tokens:b": session("b", name="ry"),
            "login_tokens:ghost": session("ghost", with_user=False),
        }
    )
    assert tokens(online.list(None, "ry")) == ["b"]
    assert tokens(online.list(None, "nobody")) == []
    assert tokens(online.list(None, "admin")) == [
        "a"
    ]  # the ghost takes the branch for a user without a user: dropped


def test_both_filters_must_match():
    online, _ = controller(
        {
            "login_tokens:a": session("a", name="admin", ip="127.0.0.1"),
            "login_tokens:b": session("b", name="ry", ip="127.0.0.1"),
        }
    )
    assert tokens(online.list("127.0.0.1", "admin")) == ["a"]
    assert tokens(online.list("10.0.0.8", "admin")) == []


def test_a_session_that_vanished_between_keys_and_get():
    online, _ = controller({"login_tokens:gone": None})  # getCacheObject answers null for it
    assert tokens(online.list(None, None)) == []  # loginUserToUserOnline(null) is null and goes
    with pytest.raises(
        AttributeError, match="NoneType"
    ):  # user.getIpaddr() through null: a NullPointerException in Java
        online.list("127.0.0.1", None)


def test_force_logout_drops_the_session_key_and_answers_success_whatever_was_there():
    online, cache = controller({"login_tokens:a": session("a")})
    assert json.loads(dumps(online.forceLogout("a"))) == {"msg": "操作成功", "code": 200}
    assert cache.deleted == ["login_tokens:a"] and cache.sessions == {}
    assert json.loads(dumps(online.forceLogout("nobody"))) == {"msg": "操作成功", "code": 200}
