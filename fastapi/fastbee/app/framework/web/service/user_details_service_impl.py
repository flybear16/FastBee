"""com.fastbee.framework.web.service.UserDetailsServiceImpl (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/UserDetailsServiceImpl.java).

loadUserByUsername is the step of a login that reads the user, refuses a deleted or disabled one,
counts a wrong password and checks the password (SysPasswordService), and builds the LoginUser.
"""

from __future__ import annotations

import logging
from typing import Any

from fastbee.app.common.core.domain.model.login_user import LoginUser
from fastbee.app.common.constant import user_constants
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.errors import ServiceException
from fastbee.web.i18n import message

log = logging.getLogger("fastbee.system")


class UserDetailsServiceImpl:
    def __init__(self) -> None:
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.passwordService = container.bean("com.fastbee.framework.web.service.SysPasswordService")
        self.permissionService = container.bean("com.fastbee.framework.web.service.SysPermissionService")

    def loadUserByUsername(self, username: str | None) -> Any:
        user = self.userService.selectUserByUserName(username)
        if string_utils.isNull(user):
            log.info("登录用户：%s 不存在.", username)
            raise ServiceException(message("user.not.exists"))
        elif user_constants.USER_DELETE == user.delFlag:
            log.info("登录用户：%s 已被删除.", username)
            raise ServiceException(message("user.password.delete"))
        elif user_constants.USER_DISABLE == user.status:
            log.info("登录用户：%s 已被停用.", username)
            raise ServiceException(message("user.blocked"))
        self.passwordService.validate(user)
        return self.createLoginUser(user)

    def createLoginUser(self, user: Any) -> LoginUser:
        return LoginUser(
            userId=user.userId,
            deptId=user.deptId,
            language=user.language,
            user=user,
            permissions=self.permissionService.getMenuPermission(user),
        )
