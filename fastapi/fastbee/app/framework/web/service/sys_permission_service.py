"""com.fastbee.framework.web.service.SysPermissionService (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/SysPermissionService.java).

The role keys and the permission strings of a user, as java.util.HashSet iterates them: an
administrator has every permission.
"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant.user_constants import ROLE_NORMAL
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.jackson import HashSet


class SysPermissionService:
    def __init__(self) -> None:
        self.roleService = container.bean("com.fastbee.system.service.ISysRoleService")
        self.menuService = container.bean("com.fastbee.system.service.ISysMenuService")

    def getRolePermission(self, user: Any) -> HashSet:
        roles = HashSet()
        if user.admin:  # the administrator has every permission
            roles.add("admin")
        else:
            for role in self.roleService.selectRolePermissionByUserId(user.userId):
                roles.add(role)
        return roles

    def getMenuPermission(self, user: Any) -> HashSet:
        perms = HashSet()
        if user.admin:
            perms.add("*:*:*")
        else:
            roles = user.roles
            if roles:  # several roles: the permissions of each are kept on it for the data scope
                for role in roles:
                    if string_utils.equals(role.status, ROLE_NORMAL) and not role.admin:
                        rolePerms = self.menuService.selectMenuPermsByRoleId(role.roleId)
                        role.permissions = rolePerms
                        perms.extend(rolePerms)
            else:
                perms.extend(self.menuService.selectMenuPermsByUserId(user.userId))
        return perms
