"""com.fastbee.web.controller.system.SysDeptController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysDeptController.java):
the departments, a CRUD list behind @PreAuthorize; every read and write is checked against the
signed-in user's data scope."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_dept import SysDept
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult
from fastbee.web.text import java_str


def _int_value(value: Any) -> int:
    """A Long unboxed against an int (or asked for intValue()): a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


def _role_keys(loginUser: Any) -> list:
    """loginUser.getUser().getRoles() mapped to their role keys."""
    if loginUser.user is None or loginUser.user.roles is None:
        raise NullPointerException(None)  # a stream over nothing
    return [role.roleKey for role in loginUser.user.roles]


class SysDeptController(BaseController):
    def __init__(self) -> None:
        self.deptService = container.bean("com.fastbee.system.service.ISysDeptService")

    def list(self, dept: SysDept) -> AjaxResult:
        depts = self.deptService.selectDeptList(dept)
        return self.success(depts)

    def excludeChild(self, deptId: int | None) -> AjaxResult:  # noqa: N802
        depts = self.deptService.selectDeptList(SysDept())
        # removeIf: the first test unboxes deptId, so a missing id fails on the first department
        kept = []
        for dept in depts:
            ancestors = string_utils.split(dept.ancestors, ",")
            if _int_value(dept.deptId) == _int_value(deptId) or (
                ancestors is not None and java_str(deptId) in ancestors
            ):
                continue
            kept.append(dept)
        return self.success(kept)

    def getInfo(self, deptId: int) -> AjaxResult:  # noqa: N802
        loginUser = security_utils.getLoginUser()
        currentRoleKeys = _role_keys(loginUser)
        if "visitor" in currentRoleKeys:
            return AjaxResult.error("游客无权限访问部门信息！", code=403)
        try:
            self.deptService.checkDeptDataScope(deptId)
        except ServiceException as e:
            return AjaxResult.error(e.message, code=403)
        dept = self.deptService.selectDeptById(deptId)
        return self.success(dept)

    def add(self, request, dept: SysDept) -> AjaxResult:
        if not self.deptService.checkDeptNameUnique(dept):
            return self.error(string_utils.format(message("dept.add.failed.name.exists"), dept.deptName))
        dept.createBy = self.getUsername()
        return self.toAjax(self.deptService.insertDept(dept))

    def edit(self, dept: SysDept) -> AjaxResult:
        deptId = dept.deptId
        self.deptService.checkDeptDataScope(deptId)
        if not self.deptService.checkDeptNameUnique(dept):
            return self.error(string_utils.format(message("dept.update.failed.name.exists"), dept.deptName))
        elif _int_value(dept.parentId) == deptId:
            return self.error(
                string_utils.format(message("dept.update.failed.parent.not.valid"), dept.deptName)
            )
        elif (
            string_utils.equals(user_constants.DEPT_DISABLE, dept.status)
            and self.deptService.selectNormalChildrenDeptById(deptId) > 0
        ):
            return self.error(message("dept.update.failed.child.not.valid"))
        dept.updateBy = self.getUsername()
        return self.toAjax(self.deptService.updateDept(dept))

    def remove(self, deptId: int) -> AjaxResult:
        if self.deptService.hasChildByDeptId(deptId):
            return self.warn(message("dept.delete.failed.child.exists"))
        if self.deptService.checkDeptExistUser(deptId):
            return self.warn(message("dept.delete.failed.user.exists"))
        self.deptService.checkDeptDataScope(deptId)
        return self.toAjax(self.deptService.deleteDeptById(deptId))
