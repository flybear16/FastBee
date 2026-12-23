"""com.fastbee.web.controller.system.SysRoleController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysRoleController.java):
the roles, a CRUD list behind @PreAuthorize with an Excel export, the users granted to a role
and the department tree of its data scope."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_dept import SysDept
from fastbee.app.common.core.domain.entity.sys_role import SysRole
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.sys_user_role import SysUserRole
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysRoleController(BaseController):
    def __init__(self) -> None:
        self.roleService = container.bean("com.fastbee.system.service.ISysRoleService")
        self.tokenService = container.bean("com.fastbee.framework.web.service.TokenService")
        self.permissionService = container.bean("com.fastbee.framework.web.service.SysPermissionService")
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.deptService = container.bean("com.fastbee.system.service.ISysDeptService")

    def list(self, role: SysRole) -> TableDataInfo:
        self.startPage()
        rows = self.roleService.selectRoleList(role)
        return self.getDataTable(rows)

    def export(self, response, role: SysRole) -> None:
        rows = self.roleService.selectRoleList(role)
        ExcelUtil(SysRole).exportExcel(response, rows, "角色数据")

    def getInfo(self, roleId: int) -> AjaxResult:  # noqa: N802
        self.roleService.checkRoleDataScope(roleId)
        return self.success(self.roleService.selectRoleById(roleId))

    def add(self, role: SysRole) -> AjaxResult:
        if not self.roleService.checkRoleNameUnique(role):
            return self.error(string_utils.format(message("role.add.failed.name.exists"), role.roleName))
        elif not self.roleService.checkRoleKeyUnique(role):
            return self.error(string_utils.format(message("role.add.failed.key.exists"), role.roleName))
        role.createBy = self.getUsername()
        return self.toAjax(self.roleService.insertRole(role))

    def edit(self, role: SysRole) -> AjaxResult:
        self.roleService.checkRoleAllowed(role)
        self.roleService.checkRoleDataScope(role.roleId)
        if not self.roleService.checkRoleNameUnique(role):
            return self.error(string_utils.format(message("role.update.failed.name.exists"), role.roleName))
        elif not self.roleService.checkRoleKeyUnique(role):
            return self.error(string_utils.format(message("role.update.failed.key.exists"), role.roleName))
        role.updateBy = self.getUsername()
        if self.roleService.updateRole(role) > 0:
            # the signed-in user's permissions in the cache follow the change, unless they are the admin's
            loginUser = self.getLoginUser()
            if string_utils.isNotNull(loginUser.user) and not loginUser.user.admin:
                loginUser.user = self.userService.selectUserByUserName(loginUser.user.userName)
                loginUser.permissions = self.permissionService.getMenuPermission(loginUser.user)
                self.tokenService.setLoginUser(loginUser)
            return self.success()
        return self.error(string_utils.format(message("role.update.failed"), role.roleName))

    def dataScope(self, role: SysRole) -> AjaxResult:  # noqa: N802
        self.roleService.checkRoleAllowed(role)
        self.roleService.checkRoleDataScope(role.roleId)
        return self.toAjax(self.roleService.authDataScope(role))

    def changeStatus(self, role: SysRole) -> AjaxResult:  # noqa: N802
        self.roleService.checkRoleAllowed(role)
        self.roleService.checkRoleDataScope(role.roleId)
        role.updateBy = self.getUsername()
        return self.toAjax(self.roleService.updateRoleStatus(role))

    def remove(self, roleIds: list) -> AjaxResult:
        return self.toAjax(self.roleService.deleteRoleByIds(roleIds))

    def optionselect(self) -> AjaxResult:
        return self.success(self.roleService.selectRoleAll())

    def allocatedList(self, user: SysUser) -> TableDataInfo:  # noqa: N802
        self.startPage()
        rows = self.userService.selectAllocatedList(user)
        return self.getDataTable(rows)

    def unallocatedList(self, user: SysUser) -> TableDataInfo:  # noqa: N802
        self.startPage()
        rows = self.userService.selectUnallocatedList(user)
        return self.getDataTable(rows)

    def cancelAuthUser(self, userRole: SysUserRole) -> AjaxResult:  # noqa: N802
        return self.toAjax(self.roleService.deleteAuthUser(userRole))

    def cancelAuthUserAll(self, roleId: int | None, userIds: list) -> AjaxResult:  # noqa: N802
        return self.toAjax(self.roleService.deleteAuthUsers(roleId, userIds))

    def selectAuthUserAll(self, roleId: int | None, userIds: list) -> AjaxResult:  # noqa: N802
        self.roleService.checkRoleDataScope(roleId)
        return self.toAjax(self.roleService.insertAuthUsers(roleId, userIds))

    def deptTree(self, roleId: int) -> AjaxResult:
        ajax = AjaxResult.success()
        ajax.put("checkedKeys", self.deptService.selectDeptListByRoleId(roleId))
        ajax.put("depts", self.deptService.selectDeptTreeList(SysDept()))
        return ajax
