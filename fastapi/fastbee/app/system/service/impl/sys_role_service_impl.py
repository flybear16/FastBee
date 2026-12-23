"""com.fastbee.system.service.impl.SysRoleServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysRoleServiceImpl.java).

The roles: a list narrowed by the signed-in user's data scope and role, the checks before a save
or a delete, the role's menus and departments, and the users a role is granted to.
"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.core.domain.entity.sys_role import SysRole
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.framework.aspectj.data_scope_aspect import DataScope
from fastbee.app.system.domain.sys_role_dept import SysRoleDept
from fastbee.app.system.domain.sys_role_menu import SysRoleMenu
from fastbee.app.system.domain.sys_user_role import SysUserRole
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.jackson import HashSet
from fastbee.web.text import java_split, java_str


def _long_value(value: Any) -> int:
    """A Long unboxed or asked for longValue(): a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


def _new_role(roleId: int | None = None) -> SysRole:
    """new SysRole(roleId)."""
    role = SysRole()
    role.roleId = roleId
    return role


class SysRoleServiceImpl:
    def __init__(self) -> None:
        self.roleMapper = container.bean("com.fastbee.system.mapper.SysRoleMapper")
        self.roleMenuMapper = container.bean("com.fastbee.system.mapper.SysRoleMenuMapper")
        self.userRoleMapper = container.bean("com.fastbee.system.mapper.SysUserRoleMapper")
        self.roleDeptMapper = container.bean("com.fastbee.system.mapper.SysRoleDeptMapper")

    @DataScope(dept_alias="d")
    def selectRoleList(self, role: Any) -> list:
        loginUser = security_utils.getLoginUser()
        if loginUser.user is None or loginUser.user.roles is None:  # a stream over nothing
            raise NullPointerException(None)
        currentRoleKeys = [r.roleKey for r in loginUser.user.roles]
        if "visitor" in currentRoleKeys:
            return []
        roleList = self.roleMapper.selectRoleList(role)
        if not roleList:  # CollectionUtils.isEmpty
            return []
        currentUserId = _long_value(loginUser.user.userId)
        if security_utils.isAdmin(currentUserId):
            return roleList
        return [r for r in roleList if not r.admin]

    def selectRolesByUserId(self, userId: int | None) -> list:  # noqa: N802
        userRoles = self.roleMapper.selectRolePermissionByUserId(userId)
        roles = self.selectRoleAll()
        for role in roles:
            for userRole in userRoles:
                if _long_value(role.roleId) == _long_value(userRole.roleId):
                    role.flag = True
                    break
        return roles

    def selectRolePermissionByUserId(self, userId: int | None) -> HashSet:  # noqa: N802
        perms = self.roleMapper.selectRolePermissionByUserId(userId)
        permsSet = HashSet()
        for perm in perms:
            if string_utils.isNotNull(perm):
                for role in java_split(string_utils.trim(perm.roleKey), ","):
                    permsSet.add(role)
        return permsSet

    def selectRoleAll(self) -> list:  # noqa: N802
        return self.selectRoleList(SysRole())  # SpringUtils.getAopProxy(this): the data scope applies

    def selectRoleListByUserId(self, userId: int | None) -> list:  # noqa: N802
        return self.roleMapper.selectRoleListByUserId(userId)

    def selectRoleById(self, roleId: int | None) -> Any:  # noqa: N802
        return self.roleMapper.selectRoleById(roleId)

    def checkRoleNameUnique(self, role: Any) -> bool:  # noqa: N802
        roleId = -1 if string_utils.isNull(role.roleId) else role.roleId
        info = self.roleMapper.checkRoleNameUnique(role.roleName)
        if string_utils.isNotNull(info) and _long_value(info.roleId) != _long_value(roleId):
            return user_constants.NOT_UNIQUE
        return user_constants.UNIQUE

    def checkRoleKeyUnique(self, role: Any) -> bool:  # noqa: N802
        roleId = -1 if string_utils.isNull(role.roleId) else role.roleId
        info = self.roleMapper.checkRoleKeyUnique(role.roleKey)
        if string_utils.isNotNull(info) and _long_value(info.roleId) != _long_value(roleId):
            return user_constants.NOT_UNIQUE
        return user_constants.UNIQUE

    def checkRoleAllowed(self, role: Any) -> None:  # noqa: N802
        if string_utils.isNotNull(role.roleId) and role.admin:
            raise ServiceException("不允许操作超级管理员角色")

    def checkRoleDataScope(self, *roleIds: int | None) -> None:  # noqa: N802
        if not security_utils.isAdmin(security_utils.getUserId()):
            for roleId in roleIds:
                roles = self.selectRoleList(_new_role(roleId))  # through the proxy: the data scope applies
                if string_utils.isEmpty(roles):
                    raise ServiceException("没有权限访问角色数据！")

    def countUserRoleByRoleId(self, roleId: int | None) -> int:  # noqa: N802
        return self.userRoleMapper.countUserRoleByRoleId(roleId)

    @transactional
    def insertRole(self, role: Any) -> int:
        self.roleMapper.insertRole(role)  # the generated key lands in role.roleId
        return self.insertRoleMenu(role)

    @transactional
    def updateRole(self, role: Any) -> int:
        self.roleMapper.updateRole(role)
        self.roleMenuMapper.deleteRoleMenuByRoleId(role.roleId)
        return self.insertRoleMenu(role)

    def updateRoleStatus(self, role: Any) -> int:  # noqa: N802
        return self.roleMapper.updateRole(role)

    @transactional
    def authDataScope(self, role: Any) -> int:
        self.roleMapper.updateRole(role)
        self.roleDeptMapper.deleteRoleDeptByRoleId(role.roleId)
        return self.insertRoleDept(role)

    def insertRoleMenu(self, role: Any) -> int:  # noqa: N802
        rows = 1
        menuIds = role.menuIds
        if menuIds is None:  # the enhanced for over a null array
            raise NullPointerException(None)
        list_ = []
        for menuId in menuIds:
            rm = SysRoleMenu()
            rm.roleId = role.roleId
            rm.menuId = menuId
            list_.append(rm)
        if len(list_) > 0:
            rows = self.roleMenuMapper.batchRoleMenu(list_)
        return rows

    def insertRoleDept(self, role: Any) -> int:  # noqa: N802
        rows = 1
        deptIds = role.deptIds
        if deptIds is None:
            raise NullPointerException(None)
        list_ = []
        for deptId in deptIds:
            rd = SysRoleDept()
            rd.roleId = role.roleId
            rd.deptId = deptId
            list_.append(rd)
        if len(list_) > 0:
            rows = self.roleDeptMapper.batchRoleDept(list_)
        return rows

    @transactional
    def deleteRoleById(self, roleId: int | None) -> int:  # noqa: N802
        self.roleMenuMapper.deleteRoleMenuByRoleId(roleId)
        self.roleDeptMapper.deleteRoleDeptByRoleId(roleId)
        return self.roleMapper.deleteRoleById(roleId)

    @transactional
    def deleteRoleByIds(self, roleIds: list) -> int:  # noqa: N802
        for roleId in roleIds:
            self.checkRoleAllowed(_new_role(roleId))
            self.checkRoleDataScope(roleId)
            role = self.selectRoleById(roleId)
            if self.countUserRoleByRoleId(roleId) > 0:
                raise ServiceException(f"{java_str(role.roleName)}已分配,不能删除")
        self.roleMenuMapper.deleteRoleMenu(roleIds)
        self.roleDeptMapper.deleteRoleDept(roleIds)
        return self.roleMapper.deleteRoleByIds(roleIds)

    def deleteAuthUser(self, userRole: SysUserRole) -> int:  # noqa: N802
        return self.userRoleMapper.deleteUserRoleInfo(userRole)

    def deleteAuthUsers(self, roleId: int | None, userIds: list) -> int:  # noqa: N802
        return self.userRoleMapper.deleteUserRoleInfos(roleId, userIds)

    def insertAuthUsers(self, roleId: int | None, userIds: list) -> int:
        list_ = []
        for userId in userIds:  # a null array is a NullPointerException
            ur = SysUserRole()
            ur.userId = userId
            ur.roleId = roleId
            list_.append(ur)
        return self.userRoleMapper.batchUserRole(list_)
