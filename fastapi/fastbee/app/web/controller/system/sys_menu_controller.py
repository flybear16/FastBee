"""com.fastbee.web.controller.system.SysMenuController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysMenuController.java):
the menus: the tree the signed-in user may see, the tree the role dialog shows, and the CRUD
behind @PreAuthorize."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_menu import SysMenu
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult


def _long_value(value: Any) -> int:
    """A Long unboxed or asked for a member: a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


class SysMenuController(BaseController):
    def __init__(self) -> None:
        self.menuService = container.bean("com.fastbee.system.service.ISysMenuService")

    def list(self, menu: SysMenu) -> AjaxResult:
        menus = self.menuService.selectMenuList(menu, self.getUserId())
        return self.success(menus)

    def getInfo(self, menuId: int) -> AjaxResult:  # noqa: N802
        return self.success(self.menuService.selectMenuById(menuId))

    def treeselect(self, menu: SysMenu) -> AjaxResult:
        menus = self.menuService.selectMenuList(menu, self.getUserId())
        return self.success(self.menuService.buildMenuTreeSelect(menus))

    def roleMenuTreeselect(self, roleId: int) -> AjaxResult:  # noqa: N802
        menus = self.menuService.selectMenuList(self.getUserId())
        ajax = AjaxResult.success()
        ajax.put("checkedKeys", self.menuService.selectMenuListByRoleId(roleId))
        ajax.put("menus", self.menuService.buildMenuTreeSelect(menus))
        return ajax

    def add(self, menu: SysMenu) -> AjaxResult:
        if not self.menuService.checkMenuNameUnique(menu):
            return self.error(string_utils.format(message("menu.add.failed.name.exists"), menu.menuName))
        elif user_constants.YES_FRAME == menu.isFrame and not string_utils.ishttp(menu.path):
            return self.error(string_utils.format(message("menu.add.failed.path.not.valid"), menu.menuName))
        menu.createBy = self.getUsername()
        return self.toAjax(self.menuService.insertMenu(menu))

    def edit(self, menu: SysMenu) -> AjaxResult:
        if not self.menuService.checkMenuNameUnique(menu):
            return self.error(string_utils.format(message("menu.update.failed.name.exists"), menu.menuName))
        elif user_constants.YES_FRAME == menu.isFrame and not string_utils.ishttp(menu.path):
            return self.error(
                string_utils.format(message("menu.update.failed.path.not.valid"), menu.menuName)
            )
        elif _long_value(menu.menuId) == menu.parentId:
            return self.error(
                string_utils.format(message("menu.update.failed.parent.not.valid"), menu.menuName)
            )
        menu.updateBy = self.getUsername()
        return self.toAjax(self.menuService.updateMenu(menu))

    def remove(self, menuId: int) -> AjaxResult:
        if self.menuService.hasChildByMenuId(menuId):
            return self.warn(message("menu.delete.failed.child.exists"))
        if self.menuService.checkMenuExistRole(menuId):
            return self.warn(message("menu.delete.failed.role.exists"))
        return self.toAjax(self.menuService.deleteMenuById(menuId))
