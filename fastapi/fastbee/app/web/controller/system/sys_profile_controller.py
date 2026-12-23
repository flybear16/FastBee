"""com.fastbee.web.controller.system.SysProfileController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysProfileController.java):
the signed-in user's own page: the profile, its edition, the password and the avatar."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.constant import user_constants
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.enums.social_platform_type import listWechatPlatform
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.common.utils.file import file_upload_utils, mime_type_utils
from fastbee.app.common.utils.password_policy import isDefault
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult


class SysProfileController(BaseController):
    def __init__(self) -> None:
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.tokenService = container.bean("com.fastbee.framework.web.service.TokenService")
        self.iUserSocialProfileService = container.bean("com.fastbee.iot.service.IUserSocialProfileService")

    def profile(self) -> AjaxResult:
        loginUser = self.getLoginUser()
        user = loginUser.user
        ajax = AjaxResult.success(user)
        ajax.put("roleGroup", self.userService.selectUserRoleGroup(loginUser.username))
        ajax.put("postGroup", self.userService.selectUserPostGroup(loginUser.username))
        socialProfileList = self.iUserSocialProfileService.selectUserSocialProfile(loginUser.userId)
        userSocialProfile = next(
            (s for s in socialProfileList if s.sourceClient in listWechatPlatform and "1" == s.status), None
        )
        ajax.put("socialGroup", socialProfileList)
        ajax.put("wxBind", userSocialProfile is not None)
        return ajax

    def updateProfile(self, user: SysUser) -> AjaxResult:
        loginUser = self.getLoginUser()
        currentUser = loginUser.user
        if currentUser is None:  # currentUser.setNickName(...)
            raise NullPointerException(None)
        currentUser.nickName = user.nickName
        currentUser.email = user.email
        currentUser.phonenumber = user.phonenumber
        currentUser.sex = user.sex
        if string_utils.isNotEmpty(user.phonenumber) and not self.userService.checkPhoneUnique(currentUser):
            return self.error(string_utils.format(message("user.update.failed.phone.exists"), user.userName))
        if string_utils.isNotEmpty(user.email) and not self.userService.checkEmailUnique(currentUser):
            return self.error(string_utils.format(message("user.update.failed.email.exists"), user.userName))
        if self.userService.updateUserProfile(currentUser) > 0:
            self.tokenService.setLoginUser(loginUser)  # 更新缓存用户信息
            return self.success()
        return self.error(message("user.update.failed"))

    def updatePwd(self, params: dict | None) -> AjaxResult:  # noqa: N802
        if params is None:  # params.get(...)
            raise NullPointerException(None)
        oldPassword = params.get("oldPassword")
        newPassword = params.get("newPassword")
        if (
            newPassword is None
            or len(newPassword) < user_constants.PASSWORD_MIN_LENGTH
            or len(newPassword) > user_constants.PASSWORD_MAX_LENGTH
            or isDefault(newPassword)
        ):
            return self.error("请输入符合长度要求且不是出厂默认值的新密码")
        # this session, not the last one stored under the shared user-id cache
        loginUser = security_utils.getLoginUser()
        userName = loginUser.username
        currentUser = self.userService.selectUserById(loginUser.userId)
        if currentUser is None or "0" != currentUser.status or "2" == currentUser.delFlag:
            return self.error("当前账号不可用，请重新登录")
        # a restricted session issued before another session changed the password must not
        # regain the account by checking the old, cached default-password hash
        password = currentUser.password
        if not security_utils.matchesPassword(oldPassword, password):
            return self.error(message("user.update.failed.password.wrong"))
        if security_utils.matchesPassword(newPassword, password):
            return self.error(message("user.update.failed.password.same"))
        newPassword = security_utils.encryptPassword(newPassword)
        if self.userService.resetUserPwd(userName, newPassword) > 0:
            loginUser.user.password = newPassword  # 更新缓存用户密码
            loginUser.needChangePwd = False
            self.tokenService.setLoginUser(loginUser)
            return self.success()
        return self.error(message("user.update.password.failed"))

    def avatar(self, file: Any) -> AjaxResult:
        if not file.isEmpty():
            loginUser = self.getLoginUser()
            avatar = file_upload_utils.upload(
                RuoYiConfig.getAvatarPath(), file, mime_type_utils.IMAGE_EXTENSION
            )
            if self.userService.updateUserAvatar(loginUser.username, avatar):
                ajax = AjaxResult.success()
                ajax.put("imgUrl", avatar)
                loginUser.user.avatar = avatar  # 更新缓存用户头像
                self.tokenService.setLoginUser(loginUser)
                return ajax
        return self.error(message("user.upload.avatar.failed"))
