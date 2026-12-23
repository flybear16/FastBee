"""com.fastbee.framework.aspectj.DataScopeAspect (springboot/fastbee-framework/src/main/java/com/fastbee/framework/aspectj/DataScopeAspect.java).

@DataScope on a service method puts the data-permission filter into ``params.dataScope`` of its
first argument, which the mapper XML inserts with ``${params.dataScope}``.  The roles of the
signed-in user each contribute a condition for the permission the handler checked last; a role
with scope "1" (everything) discards the conditions before it.  A super administrator is not
filtered.  Java applies the aspect through the AOP proxy, so a call from inside the service goes
through ``SpringUtils.getAopProxy(this)``; here the decorated method is called directly.
"""

from __future__ import annotations

import functools
from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.utils import convert, security_utils, string_utils
from fastbee.app.common.utils.security_utils import isAdmin
from fastbee.web import context
from fastbee.web.errors import JavaError

DATA_SCOPE_ALL = "1"
DATA_SCOPE_CUSTOM = "2"
DATA_SCOPE_DEPT = "3"
DATA_SCOPE_DEPT_AND_CHILD = "4"
DATA_SCOPE_SELF = "5"
DATA_SCOPE = "dataScope"


def _roles(user: Any) -> list:
    if user is None or user.roles is None:  # a stream over a null collection
        raise JavaError(None)
    return user.roles


def data_scope_filter(
    args: tuple, user: Any, dept_alias: str, user_alias: str, permission: str | None
) -> None:
    """dataScopeFilter: the SQL fragment into the first argument, a BaseEntity."""
    sql = ""
    conditions: list[str | None] = []
    scope_custom_ids: list[str] = []
    for role in _roles(user):
        if (
            DATA_SCOPE_CUSTOM == role.dataScope
            and string_utils.equals(role.status, user_constants.ROLE_NORMAL)
            and string_utils.containsAny(role.permissions, *(convert.to_str_array(permission) or ()))
        ):
            scope_custom_ids.append(convert.to_str(role.roleId))
    for role in _roles(user):
        data_scope = role.dataScope
        if data_scope in conditions or string_utils.equals(role.status, user_constants.ROLE_DISABLE):
            continue
        if not string_utils.containsAny(role.permissions, *(convert.to_str_array(permission) or ())):
            continue
        if DATA_SCOPE_ALL == data_scope:
            sql = ""
            conditions.append(data_scope)
            break
        elif DATA_SCOPE_CUSTOM == data_scope:
            if len(scope_custom_ids) > 1:
                # several custom scopes in one IN
                sql += string_utils.format(
                    " OR {}.dept_id IN ( SELECT dept_id FROM sys_role_dept WHERE role_id in ({}) ) ",
                    dept_alias,
                    ",".join(scope_custom_ids),
                )
            else:
                sql += string_utils.format(
                    " OR {}.dept_id IN ( SELECT dept_id FROM sys_role_dept WHERE role_id = {} ) ",
                    dept_alias,
                    role.roleId,
                )
        elif DATA_SCOPE_DEPT == data_scope:
            sql += string_utils.format(" OR {}.dept_id = {} ", dept_alias, user.deptId)
        elif DATA_SCOPE_DEPT_AND_CHILD == data_scope:
            sql += string_utils.format(
                " OR {}.dept_id IN ( SELECT dept_id FROM sys_dept WHERE dept_id = {} or find_in_set( {} , ancestors ) )",
                dept_alias,
                user.deptId,
                user.deptId,
            )
        elif DATA_SCOPE_SELF == data_scope:
            if string_utils.isNotBlank(user_alias):
                sql += string_utils.format(" OR {}.user_id = {} ", user_alias, user.userId)
            else:
                # only the user's own data, and no user alias to name it by: nothing
                sql += string_utils.format(" OR {}.dept_id = 0 ", dept_alias)
        conditions.append(data_scope)
    # no role carries the permission, so nothing matched: no data
    if string_utils.isEmpty(conditions):
        sql += string_utils.format(" OR {}.dept_id = 0 ", dept_alias)
    if string_utils.isNotBlank(sql):
        params = args[0] if args else None
        if params is not None and hasattr(params, "params"):
            params.params[DATA_SCOPE] = " AND (" + sql[4:] + ")"


def DataScope(dept_alias: str = "", user_alias: str = "", permission: str = ""):  # noqa: N802
    """@DataScope(deptAlias = ..., userAlias = ..., permission = ...) on a service method."""

    def decorate(method):
        @functools.wraps(method)
        def with_aspect(self_, *args, **kwargs):
            target = args[0] if args else None
            if target is not None and hasattr(target, "params"):
                target.params[DATA_SCOPE] = ""
            login_user = security_utils.getLoginUser()
            if login_user is not None:
                current = login_user.user
                if current is not None and not isAdmin(current.userId):
                    effective = (
                        permission if string_utils.isNotEmpty(permission) else context.require().permission
                    )
                    data_scope_filter(args, current, dept_alias, user_alias, effective)
            return method(self_, *args, **kwargs)

        return with_aspect

    return decorate
