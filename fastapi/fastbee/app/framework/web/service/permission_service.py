"""com.fastbee.framework.web.service.PermissionService (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/PermissionService.java).

The bean is named "ss", and every @PreAuthorize in the backend calls it:
"@ss.hasPermi('system:user:list')" or "@ss.hasAnyPermi('a,b')".  A check that returns false is
an AccessDeniedException, which the dispatcher turns into the 403 body.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from fastbee.app.common.constant.constants import (
    ALL_PERMISSION,
    PERMISSION_DELIMETER,
    ROLE_DELIMETER,
    SUPER_ADMIN,
)
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.security_utils import getLoginUser
from fastbee.web import context
from fastbee.web.text import java_split


class PermissionService:
    def hasPermi(self, permission: str | None) -> bool:
        if string_utils.isEmpty(permission):
            return False
        loginUser = getLoginUser()
        if loginUser is None or string_utils.isEmpty(loginUser.permissions):
            return False
        context.require().permission = permission  # PermissionContextHolder.setContext
        return self.hasPermissions(loginUser.permissions, permission)

    def lacksPermi(self, permission: str | None) -> bool:
        return self.hasPermi(permission) is not True

    def hasAnyPermi(self, permissions: str | None) -> bool:
        if string_utils.isEmpty(permissions):
            return False
        loginUser = getLoginUser()
        if loginUser is None or string_utils.isEmpty(loginUser.permissions):
            return False
        context.require().permission = permissions
        authorities = loginUser.permissions
        for permission in java_split(permissions, PERMISSION_DELIMETER):
            if self.hasPermissions(authorities, permission):
                return True
        return False

    def hasRole(self, role: str | None) -> bool:
        if string_utils.isEmpty(role):
            return False
        loginUser = getLoginUser()
        if loginUser is None or string_utils.isEmpty(loginUser.user.roles):
            return False
        for sysRole in loginUser.user.roles:
            roleKey = sysRole.roleKey
            if SUPER_ADMIN == roleKey or roleKey == string_utils.trim(role):
                return True
        return False

    def lacksRole(self, role: str | None) -> bool:
        return self.hasRole(role) is not True

    def hasAnyRoles(self, roles: str | None) -> bool:
        if string_utils.isEmpty(roles):
            return False
        return any(self.hasRole(role) for role in java_split(roles, ROLE_DELIMETER))

    def hasPermissions(self, permissions: Any, permission: str | None) -> bool:
        return ALL_PERMISSION in permissions or string_utils.trim(permission) in permissions


ss = PermissionService()


# ---------------------------------------------------------------- @PreAuthorize

_PREAUTHORIZE = re.compile(r"@ss\.(hasPermi|hasAnyPermi)\('((?:[^']|'')*)'\)\Z")


def preauthorize(expression: str) -> Callable[[], bool]:
    """The check a @PreAuthorize expression stands for.

    The backend uses two shapes only (@ss.hasPermi and @ss.hasAnyPermi with one quoted argument,
    '' inside it for a quote).  Any other expression fails here, at registration time, rather
    than being waved through as allowed when a handler runs.
    """
    match = _PREAUTHORIZE.match(expression.strip())
    if match is None:
        raise ValueError(f"unsupported @PreAuthorize expression: {expression!r}")
    method, value = match.group(1), match.group(2).replace("''", "'")
    check = getattr(ss, method)

    def run() -> bool:
        result = check(value)
        if not isinstance(result, bool):  # SpEL needs a Boolean; anything else is an evaluation error
            raise TypeError(f"{expression!r} did not evaluate to a boolean")
        return result

    run.method, run.value = method, value  # what the expression says, for the router and the logs
    return run
