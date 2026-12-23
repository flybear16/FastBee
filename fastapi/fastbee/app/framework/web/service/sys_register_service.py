"""com.fastbee.framework.web.service.SysRegisterService (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/SysRegisterService.java):
what a self-registered account must satisfy, and the captcha check it goes through first when
captchas are on.  The answers are the Chinese texts themselves, not message codes."""

from __future__ import annotations

from fastbee.app.common.constant.cache_constants import CAPTCHA_CODE_KEY
from fastbee.app.common.constant.constants import REGISTER
from fastbee.app.common.constant.user_constants import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    USERNAME_MAX_LENGTH,
    USERNAME_MIN_LENGTH,
)
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.framework.manager.async_manager import me
from fastbee.app.framework.manager.factory.async_factory import AsyncFactory
from fastbee.web import container
from fastbee.web.errors import CaptchaException, CaptchaExpireException, JavaError
from fastbee.web.i18n import message


def _length(text: str) -> int:
    """String.length(): UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


class SysRegisterService:
    def __init__(self) -> None:
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def register(self, registerBody) -> str:
        """注册: the reason the account was refused, "" when it was made (and a login log queued)."""
        msg = ""
        username, password = registerBody.username, registerBody.password
        sysUser = SysUser()
        sysUser.userName = username

        captchaEnabled = self.configService.selectCaptchaEnabled()  # 验证码开关
        if captchaEnabled:
            self.validateCaptcha(username, registerBody.code, registerBody.uuid)

        if string_utils.isEmpty(username):
            msg = "用户名不能为空"
        elif string_utils.isEmpty(password):
            msg = "用户密码不能为空"
        elif _length(username) < USERNAME_MIN_LENGTH or _length(username) > USERNAME_MAX_LENGTH:
            msg = "账户长度必须在2到20个字符之间"
        elif _length(password) < PASSWORD_MIN_LENGTH or _length(password) > PASSWORD_MAX_LENGTH:
            msg = "密码长度必须在5到20个字符之间"
        elif not self.userService.checkUserNameUnique(sysUser):
            msg = "保存用户'" + username + "'失败，注册账号已存在"
        else:
            sysUser.nickName = username
            sysUser.password = security_utils.encryptPassword(password)
            regFlag = self.userService.registerUser(sysUser)
            if not regFlag:
                msg = "注册失败,请联系系统管理人员"
            else:
                me().execute(
                    AsyncFactory.recordLogininfor(username, REGISTER, message("user.register.success"))
                )
        return msg

    def validateCaptcha(self, username: str | None, code: str | None, uuid: str | None) -> None:
        """校验验证码: the captcha of the request's uuid, spent by the lookup.  The username is not
        used here; unlike the login it writes no login log on a wrong code."""
        verifyKey = CAPTCHA_CODE_KEY + string_utils.nvl(uuid, "")
        captcha = self.redisCache.getCacheObject(verifyKey)
        self.redisCache.deleteObject(verifyKey)
        if captcha is None:
            raise CaptchaExpireException()
        if code is None:  # code.equalsIgnoreCase(captcha) on a null code
            raise JavaError(None)
        if code.lower() != str(captcha).lower():
            raise CaptchaException()
