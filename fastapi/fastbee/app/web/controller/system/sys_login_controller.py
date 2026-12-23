"""com.fastbee.web.controller.system.SysLoginController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysLoginController.java).

POST /login answers the session token; GET /getInfo the user with its roles and permissions, and
GET /getRouters the menu tree of the user as the front end's routes.
"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant.constants import LANGUAGE, TOKEN
from fastbee.app.common.utils import password_policy
from fastbee.app.common.utils.security_utils import getLoginUser, getUserId
from fastbee.web import container
from fastbee.web.jackson import AjaxResult


def _set(value: Any) -> set:
    """The entries of a Java Set, as Python set() sees them for equals."""
    return set() if value is None else set(value)


class SysLoginController:
    def __init__(self) -> None:
        self.loginService = container.bean("com.fastbee.framework.web.service.SysLoginService")
        self.menuService = container.bean("com.fastbee.system.service.ISysMenuService")
        self.permissionService = container.bean("com.fastbee.framework.web.service.SysPermissionService")
        self.tokenService = container.bean("com.fastbee.framework.web.service.TokenService")

    def login(self, request: Any, loginBody: Any) -> AjaxResult:
        ajax = AjaxResult.success()
        token = self.loginService.login(
            loginBody.username,
            loginBody.password,
            loginBody.code,
            loginBody.uuid,
            request.getHeader(LANGUAGE),
        )
        ajax.put(TOKEN, token)
        ajax.put(
            "needChangePwd", password_policy.requiresChange(self.tokenService.getLoginUserByToken(token))
        )
        return ajax

    def getInfo(self) -> AjaxResult:
        loginUser = getLoginUser()
        user = loginUser.user
        roles = self.permissionService.getRolePermission(user)
        permissions = self.permissionService.getMenuPermission(user)
        if _set(loginUser.permissions) != _set(permissions):
            loginUser.permissions = permissions
            self.tokenService.refreshToken(loginUser)
        ajax = AjaxResult.success()
        ajax.put("user", user)
        ajax.put("needChangePwd", password_policy.requiresChange(loginUser))
        ajax.put("roles", roles)
        ajax.put("permissions", permissions)
        return ajax

    def getRouters(self, request: Any) -> AjaxResult:
        userId = getUserId()
        menus = self.menuService.selectMenuTreeByUserId(userId, request.getHeader(LANGUAGE))
        return AjaxResult.success(self.menuService.buildMenus(menus))
