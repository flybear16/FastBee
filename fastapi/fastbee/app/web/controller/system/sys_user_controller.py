"""com.fastbee.web.controller.system.SysUserController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysUserController.java):
the users, a CRUD list behind @PreAuthorize with an Excel export and import; the detail, the
roles a user is granted and the department tree of the user page."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_dept import SysDept
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


def _role_keys(user: Any) -> list:
    """user.getRoles() mapped to their keys; the stream over a null list is a NullPointerException."""
    if user.roles is None:
        raise NullPointerException(None)
    return [role.roleKey for role in user.roles]


class SysUserController(BaseController):
    def __init__(self) -> None:
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.roleService = container.bean("com.fastbee.system.service.ISysRoleService")
        self.deptService = container.bean("com.fastbee.system.service.ISysDeptService")
        self.postService = container.bean("com.fastbee.system.service.ISysPostService")

    def list(self, user: SysUser) -> TableDataInfo:
        self.startPage()
        rows = self.userService.selectUserList(user)
        return self.getDataTable(rows)

    def export(self, response, user: SysUser) -> None:
        rows = self.userService.selectUserList(user)
        ExcelUtil(SysUser).exportExcel(response, rows, "用户数据")

    def importData(self, file, updateSupport: bool) -> AjaxResult:  # noqa: N802
        userList = ExcelUtil(SysUser).importExcel(file.getInputStream())
        operName = self.getUsername()
        text = self.userService.importUser(userList, updateSupport, operName)
        return self.success(text)

    def importTemplate(self, response) -> None:  # noqa: N802
        ExcelUtil(SysUser).importTemplateExcel(response, "用户数据")

    def getInfo(self, userId: int | None = None) -> AjaxResult:  # noqa: N802
        ajax = AjaxResult.success()
        currentUser = security_utils.getLoginUser().user
        currentUserId = currentUser.userId
        if "visitor" in _role_keys(currentUser):
            return AjaxResult.error("游客无权限访问用户信息！", code=403)
        if string_utils.isNotNull(userId):
            try:
                self.userService.checkUserDataScope(userId)
            except ServiceException as e:
                return AjaxResult.error(e.message, code=403)
            sysUser = self.userService.selectUserById(userId)
            if not security_utils.isAdmin(currentUserId):  # 非超管过滤超管角色信息
                sysUser.roles = [r for r in sysUser.roles if not r.admin]
            # 封装数据
            ajax.put(AjaxResult.DATA_TAG, sysUser)
            ajax.put("postIds", self.postService.selectPostListByUserId(userId))
            ajax.put("roleIds", [r.roleId for r in sysUser.roles])
        # 角色/岗位列表过滤
        roles = self.roleService.selectRoleAll()
        ajax.put(
            "roles", roles if security_utils.isAdmin(currentUserId) else [r for r in roles if not r.admin]
        )
        if security_utils.isAdmin(currentUserId):
            ajax.put("posts", self.postService.selectPostAll())  # 超管：返回所有岗位
        else:
            ajax.put("posts", self.postService.selectPostListByUserId(currentUserId))  # 非超管：自己的岗位
        return ajax

    def _uniqueError(self, code: str, user: Any) -> AjaxResult:  # noqa: N802
        return self.error(string_utils.format(message(code), user.userName))

    def add(self, user: SysUser) -> AjaxResult:
        self.deptService.checkDeptDataScope(user.deptId)
        self.roleService.checkRoleDataScope(user.roleIds)
        if not self.userService.checkUserNameUnique(user):
            return self._uniqueError("user.add.failed.name.exists", user)
        elif string_utils.isNotEmpty(user.phonenumber) and not self.userService.checkPhoneUnique(user):
            return self._uniqueError("user.add.failed.phone.exists", user)
        elif string_utils.isNotEmpty(user.email) and not self.userService.checkEmailUnique(user):
            return self._uniqueError("user.add.failed.email.exists", user)
        user.createBy = self.getUsername()
        user.password = security_utils.encryptPassword(user.password)
        return self.toAjax(self.userService.insertUser(user))

    def edit(self, user: SysUser) -> AjaxResult:
        self.userService.checkUserAllowed(user)
        self.userService.checkUserDataScope(user.userId)
        self.deptService.checkDeptDataScope(user.deptId)
        self.roleService.checkRoleDataScope(user.roleIds)
        if not self.userService.checkUserNameUnique(user):
            return self._uniqueError("user.update.failed.name.exists", user)
        elif string_utils.isNotEmpty(user.phonenumber) and not self.userService.checkPhoneUnique(user):
            return self._uniqueError("user.update.failed.phone.exists", user)
        elif string_utils.isNotEmpty(user.email) and not self.userService.checkEmailUnique(user):
            return self._uniqueError("user.update.failed.email.exists", user)
        user.updateBy = self.getUsername()
        return self.toAjax(self.userService.updateUser(user))

    def remove(self, userIds: list) -> AjaxResult:
        if self.getUserId() in userIds:  # ArrayUtils.contains
            return self.error(message("user.delete.failed"))
        return self.toAjax(self.userService.deleteUserByIds(userIds))

    def resetPwd(self, user: SysUser) -> AjaxResult:  # noqa: N802
        self.userService.checkUserAllowed(user)
        self.userService.checkUserDataScope(user.userId)
        user.password = security_utils.encryptPassword(user.password)
        user.updateBy = self.getUsername()
        return self.toAjax(self.userService.resetPwd(user))

    def changeStatus(self, user: SysUser) -> AjaxResult:  # noqa: N802
        self.userService.checkUserAllowed(user)
        self.userService.checkUserDataScope(user.userId)
        user.updateBy = self.getUsername()
        return self.toAjax(self.userService.updateUserStatus(user))

    def authRole(self, userId: int) -> AjaxResult:  # noqa: N802
        ajax = AjaxResult.success()
        currentUser = security_utils.getLoginUser().user
        currentUserId = currentUser.userId
        if "visitor" in _role_keys(currentUser):
            return AjaxResult.error("游客无权限访问用户授权角色信息！", code=403)
        try:
            self.userService.checkUserDataScope(userId)
        except ServiceException as e:
            return AjaxResult.error(e.message, code=403)
        user = self.userService.selectUserById(userId)
        roles = self.roleService.selectRolesByUserId(userId)
        ajax.put("user", user)
        ajax.put(
            "roles", roles if security_utils.isAdmin(currentUserId) else [r for r in roles if not r.admin]
        )
        return ajax

    def insertAuthRole(self, userId: int | None, roleIds: list) -> AjaxResult:  # noqa: N802
        self.userService.checkUserDataScope(userId)
        self.roleService.checkRoleDataScope(roleIds)
        self.userService.insertUserAuth(userId, roleIds)
        return self.success()

    def deptTree(self, dept: SysDept) -> AjaxResult:
        return self.success(self.deptService.selectDeptTreeList(dept))
