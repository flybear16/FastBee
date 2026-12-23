"""com.fastbee.system.service.impl.SysDeptServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysDeptServiceImpl.java).

The departments: a list filtered by the signed-in user's data scope, a tree built from the
list, the checks before a save, and the ancestors column kept in step when a department
moves.
"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.core.domain.entity.sys_dept import SysDept
from fastbee.app.common.core.domain.tree_select import TreeSelect
from fastbee.app.common.utils import convert, security_utils, string_utils
from fastbee.app.common.utils.security_utils import isAdmin
from fastbee.app.framework.aspectj.data_scope_aspect import DataScope
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.text import java_str


def _long_value(value: Any) -> int:
    """A Long unboxed or asked for longValue(): a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


def _stream(items: Any) -> list:
    """A collection a stream is made of: a NullPointerException when it is null."""
    if items is None:
        raise NullPointerException(None)
    return items


def tree_select_of(dept: Any) -> TreeSelect:
    """new TreeSelect(SysDept)."""
    node = TreeSelect()
    node.id = dept.deptId
    node.label = dept.deptName
    node.children = [tree_select_of(child) for child in _stream(dept.children)]
    return node


class SysDeptServiceImpl:
    def __init__(self) -> None:
        self.deptMapper = container.bean("com.fastbee.system.mapper.SysDeptMapper")
        self.roleMapper = container.bean("com.fastbee.system.mapper.SysRoleMapper")

    @DataScope(dept_alias="d")
    def selectDeptList(self, dept: Any) -> list:
        return self.deptMapper.selectDeptList(dept)

    def selectDeptTreeList(self, dept: Any) -> list:
        depts = self.selectDeptList(dept)  # SpringUtils.getAopProxy(this): the data scope applies
        return self.buildDeptTreeSelect(depts)

    def buildDeptTree(self, depts: list) -> list:
        returnList: list = []
        tempList = [dept.deptId for dept in _stream(depts)]
        for dept in depts:
            if dept.parentId not in tempList:
                self.recursionFn(depts, dept)
                returnList.append(dept)
        if not returnList:
            returnList = depts
        return returnList

    def buildDeptTreeSelect(self, depts: list) -> list:
        deptTrees = self.buildDeptTree(depts)
        return [tree_select_of(dept) for dept in deptTrees]

    def selectDeptListByRoleId(self, roleId: int | None) -> list:
        role = self.roleMapper.selectRoleById(roleId)
        return self.deptMapper.selectDeptListByRoleId(roleId, role.deptCheckStrictly)

    def selectDeptById(self, deptId: int | None) -> Any:
        return self.deptMapper.selectDeptById(deptId)

    def selectNormalChildrenDeptById(self, deptId: int | None) -> int:
        return self.deptMapper.selectNormalChildrenDeptById(deptId)

    def hasChildByDeptId(self, deptId: int | None) -> bool:
        return self.deptMapper.hasChildByDeptId(deptId) > 0

    def checkDeptExistUser(self, deptId: int | None) -> bool:
        return self.deptMapper.checkDeptExistUser(deptId) > 0

    def checkDeptNameUnique(self, dept: Any) -> bool:
        deptId = -1 if string_utils.isNull(dept.deptId) else dept.deptId
        info = self.deptMapper.checkDeptNameUnique(dept.deptName, dept.parentId)
        if string_utils.isNotNull(info) and _long_value(info.deptId) != _long_value(deptId):
            return user_constants.NOT_UNIQUE
        return user_constants.UNIQUE

    def checkDeptDataScope(self, deptId: int | None) -> None:
        if isAdmin(security_utils.getUserId()):
            return
        queryDept = SysDept()
        accessibleDepts = self.selectDeptList(queryDept)  # through the proxy: the data scope applies
        if not accessibleDepts:
            raise ServiceException("没有权限访问部门数据！")
        hasPermission = any(dept.deptId == deptId for dept in accessibleDepts)
        if not hasPermission:
            raise ServiceException("没有权限访问该部门数据！")
        targetDept = self.selectDeptById(deptId)
        if targetDept is None:
            raise ServiceException("部门不存在！")

    def insertDept(self, dept: Any) -> int:
        info = self.deptMapper.selectDeptById(dept.parentId)
        if not user_constants.DEPT_NORMAL == info.status:
            raise ServiceException("部门停用，不允许新增")
        dept.ancestors = java_str(info.ancestors) + "," + java_str(dept.parentId)
        return self.deptMapper.insertDept(dept)

    def updateDept(self, dept: Any) -> int:
        newParentDept = self.deptMapper.selectDeptById(dept.parentId)
        oldDept = self.deptMapper.selectDeptById(dept.deptId)
        if string_utils.isNotNull(newParentDept) and string_utils.isNotNull(oldDept):
            newAncestors = java_str(newParentDept.ancestors) + "," + java_str(newParentDept.deptId)
            oldAncestors = oldDept.ancestors
            dept.ancestors = newAncestors
            self.updateDeptChildren(dept.deptId, newAncestors, oldAncestors)
        result = self.deptMapper.updateDept(dept)
        if (
            user_constants.DEPT_NORMAL == dept.status
            and string_utils.isNotEmpty(dept.ancestors)
            and not string_utils.equals("0", dept.ancestors)
        ):
            self.updateParentDeptStatusNormal(dept)
        return result

    def updateParentDeptStatusNormal(self, dept: Any) -> None:
        ancestors = dept.ancestors
        deptIds = convert.to_long_array(ancestors)
        self.deptMapper.updateDeptStatusNormal(deptIds)

    def updateDeptChildren(
        self, deptId: int | None, newAncestors: str | None, oldAncestors: str | None
    ) -> None:
        children = self.deptMapper.selectChildrenDeptById(deptId)
        for child in children:
            child.ancestors = string_utils.replaceFirst(child.ancestors, oldAncestors, newAncestors)
        if len(children) > 0:
            self.deptMapper.updateDeptChildren(children)

    def deleteDeptById(self, deptId: int | None) -> int:
        return self.deptMapper.deleteDeptById(deptId)

    def recursionFn(self, items: list, t: Any) -> None:  # noqa: N803
        childList = self.getChildList(items, t)
        t.children = childList
        for tChild in childList:
            if self.hasChild(items, tChild):
                self.recursionFn(items, tChild)

    def getChildList(self, items: list, t: Any) -> list:  # noqa: N802
        tlist = []
        for n in items:
            if string_utils.isNotNull(n.parentId) and n.parentId == _long_value(t.deptId):
                tlist.append(n)
        return tlist

    def hasChild(self, items: list, t: Any) -> bool:
        return len(self.getChildList(items, t)) > 0
