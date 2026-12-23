"""com.fastbee.system.service.impl.SysMenuServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysMenuServiceImpl.java).

The menu tree a user sees, the routes the front end builds from it, and the menu CRUD: the
checks before a save and the tree the role dialog shows.
"""

from __future__ import annotations

import logging
from typing import Any

from fastbee.app.common.constant import constants
from fastbee.app.common.constant.user_constants import (
    INNER_LINK,
    LAYOUT,
    NO_FRAME,
    PARENT_VIEW,
    TYPE_DIR,
    TYPE_MENU,
)
from fastbee.app.common.core.domain.entity.sys_menu import SysMenu
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.common.utils.security_utils import isAdmin
from fastbee.app.system.domain.vo.meta_vo import MetaVo
from fastbee.app.system.domain.vo.router_vo import RouterVo
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.text import java_split

log = logging.getLogger("fastbee.system")


def _long(value: int | None) -> int:
    """A Long used as an int: Long.intValue(), a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


def _string(value: str | None) -> str:
    """A String a method is called on: a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


def _meta_vo(
    title: str | None, icon: str | None, noCache: bool | None = None, link: str | None = None
) -> MetaVo:
    """MetaVo's constructors: (title, icon), (title, icon, link) and (title, icon, noCache, link);
    the last keeps the link only when it is an http(s) address."""
    meta = MetaVo(title=title, icon=icon)
    if noCache is not None:
        meta.noCache = noCache
        if link is not None and string_utils.ishttp(link):
            meta.link = link
    elif link is not None:
        meta.link = link
    return meta


class SysMenuServiceImpl:
    def __init__(self) -> None:
        self.menuMapper = container.bean("com.fastbee.system.mapper.SysMenuMapper")
        self.roleMapper = container.bean("com.fastbee.system.mapper.SysRoleMapper")
        self.roleMenuMapper = container.bean("com.fastbee.system.mapper.SysRoleMenuMapper")

    # ---- queries

    def selectMenuList(self, menu: Any, userId: int | None = None) -> list[Any]:
        """selectMenuList(SysMenu menu, Long userId), or selectMenuList(Long userId) with every menu."""
        if userId is None:
            menu, userId = SysMenu(), menu
        menu.language = security_utils.getLanguage()
        if isAdmin(userId):
            return self.menuMapper.selectMenuList(menu)
        menu.params["userId"] = userId
        return self.menuMapper.selectMenuListByUserId(menu)

    def selectMenuPermsByUserId(self, userId: int | None) -> set[str]:
        return self._perms(self.menuMapper.selectMenuPermsByUserId(userId))

    def selectMenuPermsByRoleId(self, roleId: int | None) -> set[str]:
        return self._perms(self.menuMapper.selectMenuPermsByRoleId(roleId))

    def selectMenuListByRoleId(self, roleId: int | None) -> list:  # noqa: N802
        role = self.roleMapper.selectRoleById(roleId)
        return self.menuMapper.selectMenuListByRoleId(roleId, role.menuCheckStrictly)

    def selectMenuById(self, menuId: int | None) -> Any:  # noqa: N802
        return self.menuMapper.selectMenuById(menuId, security_utils.getLanguage())

    def hasChildByMenuId(self, menuId: int | None) -> bool:  # noqa: N802
        return self.menuMapper.hasChildByMenuId(menuId) > 0

    def checkMenuExistRole(self, menuId: int | None) -> bool:  # noqa: N802
        return self.roleMenuMapper.checkMenuExistRole(menuId) > 0

    def checkMenuNameUnique(self, menu: Any) -> bool:  # noqa: N802
        menuId = -1 if string_utils.isNull(menu.menuId) else menu.menuId
        info = self.menuMapper.checkMenuNameUnique(menu.menuName, menu.parentId)
        if string_utils.isNotNull(info) and _long(info.menuId) != menuId:
            return False
        return True

    def insertMenu(self, menu: Any) -> int:
        return self.menuMapper.insertMenu(menu)

    def updateMenu(self, menu: Any) -> int:
        return self.menuMapper.updateMenu(menu)

    def deleteMenuById(self, menuId: int | None) -> int:  # noqa: N802
        return self.menuMapper.deleteMenuById(menuId)

    @staticmethod
    def _perms(perms: list[str | None]) -> set[str]:
        permsSet: set[str] = set()
        for perm in perms:
            if string_utils.isNotEmpty(perm):
                permsSet.update(java_split(string_utils.trim(perm), ","))
        return permsSet

    def selectMenuTreeByUserId(self, userId: int | None, language: str | None) -> list[Any]:
        if security_utils.isAdmin(userId):
            menus = self.menuMapper.selectMenuTreeAll(language)
        else:
            menus = self.menuMapper.selectMenuTreeByUserId(userId, language)
        return self.getChildPerms(menus, 0)

    # ---- the tree

    def buildMenuTree(self, menus: list[Any]) -> list[Any]:
        returnList = []
        tempList = [menu.menuId for menu in menus]
        for menu in menus:
            if menu.parentId not in tempList:  # a top-level node: collect its children
                self._recursionFn(menus, menu)
                returnList.append(menu)
        return returnList if returnList else menus

    def buildMenuTreeSelect(self, menus: list[Any]) -> list[Any]:
        """buildMenuTreeSelect: the tree as TreeSelect nodes."""
        from fastbee.app.common.core.domain.tree_select import TreeSelect

        def node_of(menu: Any) -> TreeSelect:
            if menu.children is None:  # a stream over a null collection
                raise NullPointerException(None)
            out = TreeSelect()
            out.id = menu.menuId
            out.label = menu.menuName
            out.children = [node_of(child) for child in menu.children]
            return out

        return [node_of(menu) for menu in self.buildMenuTree(menus)]

    def getChildPerms(self, list_: list[Any], parentId: int) -> list[Any]:
        returnList = []
        for t in list_:
            if _long(t.parentId) == parentId:
                self._recursionFn(list_, t)
                returnList.append(t)
        return returnList

    def _recursionFn(self, list_: list[Any], t: Any) -> None:
        childList = self._getChildList(list_, t)
        t.children = childList
        for tChild in childList:
            if self._hasChild(list_, tChild):
                self._recursionFn(list_, tChild)

    def _getChildList(self, list_: list[Any], t: Any) -> list[Any]:
        return [n for n in list_ if _long(n.parentId) == _long(t.menuId)]

    def _hasChild(self, list_: list[Any], t: Any) -> bool:
        return len(self._getChildList(list_, t)) > 0

    # ---- the routes

    def buildMenus(self, menus: list[Any]) -> list[Any]:
        routers = []
        for menu in menus:
            router = RouterVo()
            router.hidden = "1" == menu.visible
            router.name = self.getRouteName(menu)
            router.path = self.getRouterPath(menu)
            router.component = self.getComponent(menu)
            router.query = menu.query
            router.meta = _meta_vo(
                menu.menuName, menu.icon, string_utils.equals(menu.isCache, "1"), menu.path
            )
            cMenus = menu.children
            if string_utils.isNotEmpty(cMenus) and TYPE_DIR == menu.menuType:
                router.alwaysShow = True
                router.redirect = "noRedirect"
                router.children = self.buildMenus(cMenus)
            elif self.isMenuFrame(menu):
                router.meta = None
                children = RouterVo()
                children.path = menu.path
                children.component = menu.component
                children.name = self.getRouteName__name(menu.routeName, menu.path)
                children.meta = _meta_vo(
                    menu.menuName, menu.icon, string_utils.equals(menu.isCache, "1"), menu.path
                )
                children.query = menu.query
                router.children = [children]
            elif _long(menu.parentId) == 0 and self.isInnerLink(menu):
                router.meta = _meta_vo(menu.menuName, menu.icon)
                router.path = "/"
                routerPath = self.innerLinkReplaceEach(menu.path)
                children = RouterVo()
                children.path = routerPath
                children.component = INNER_LINK
                children.name = self.getRouteName__name(menu.routeName, routerPath)
                children.meta = _meta_vo(menu.menuName, menu.icon, link=menu.path)
                router.children = [children]
            routers.append(router)
        return routers

    def getRouteName(self, menu: Any) -> str | None:
        """getRouteName(SysMenu): empty for a top-level menu that is not a frame."""
        if self.isMenuFrame(menu):
            return ""
        return self.getRouteName__name(menu.routeName, menu.path)

    def getRouteName__name(self, name: str | None, path: str | None) -> str | None:
        """getRouteName(String name, String path): the configured name, else the path, capitalized."""
        routerName = name if string_utils.isNotEmpty(name) else path
        return string_utils.capitalize(routerName)

    def getRouterPath(self, menu: Any) -> str | None:
        routerPath = menu.path
        if _long(menu.parentId) != 0 and self.isInnerLink(menu):
            routerPath = self.innerLinkReplaceEach(routerPath)
        if _long(menu.parentId) == 0 and TYPE_DIR == menu.menuType and NO_FRAME == menu.isFrame:
            routerPath = "/" + menu.path
        elif self.isMenuFrame(menu):
            routerPath = "/"
        return routerPath

    def getComponent(self, menu: Any) -> str | None:
        component = LAYOUT
        if string_utils.isNotEmpty(menu.component) and not self.isMenuFrame(menu):
            component = menu.component
        elif string_utils.isEmpty(menu.component) and _long(menu.parentId) != 0 and self.isInnerLink(menu):
            component = INNER_LINK
        elif string_utils.isEmpty(menu.component) and self.isParentView(menu):
            component = PARENT_VIEW
        return component

    def isMenuFrame(self, menu: Any) -> bool:
        return _long(menu.parentId) == 0 and TYPE_MENU == menu.menuType and _string(menu.isFrame) == NO_FRAME

    def isInnerLink(self, menu: Any) -> bool:
        return _string(menu.isFrame) == NO_FRAME and string_utils.ishttp(menu.path)

    def isParentView(self, menu: Any) -> bool:
        return _long(menu.parentId) != 0 and TYPE_DIR == menu.menuType

    def innerLinkReplaceEach(self, path: str | None) -> str | None:
        return string_utils.replaceEach(
            path, [constants.HTTP, constants.HTTPS, constants.WWW, ".", ":"], ["", "", "", "/", "/"]
        )
