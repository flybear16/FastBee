"""com.fastbee.framework.web.service.SysLoginService (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/SysLoginService.java).

A login is: the captcha, the shape of the credentials, the IP blacklist, then the authentication
manager (UserDetailsServiceImpl reads the user and SysPasswordService checks the password), a
login log row and the last login on the user, and the session token.  Every failure writes a
login log row too, 10 ms later on the scheduler.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from fastbee.app.common.constant.cache_constants import CAPTCHA_CODE_KEY
from fastbee.app.common.constant.constants import LOGIN_FAIL, LOGIN_SUCCESS
from fastbee.app.common.constant.user_constants import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    USERNAME_MAX_LENGTH,
    USERNAME_MIN_LENGTH,
)
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.utils import password_policy, string_utils
from fastbee.app.common.utils.ip import ip_utils
from fastbee.app.framework.manager.async_manager import me
from fastbee.app.framework.manager.factory.async_factory import AsyncFactory
from fastbee.security.authentication import AuthenticationContextHolder, UsernamePasswordAuthenticationToken
from fastbee.security.authentication_manager import BadCredentialsException, authenticate
from fastbee.web import container
from fastbee.web.errors import (
    BlackListException,
    CaptchaException,
    CaptchaExpireException,
    JavaError,
    ServiceException,
    UserNotExistsException,
    UserPasswordNotMatchException,
)
from fastbee.web.i18n import message
from fastbee.web.jackson import DB_TZ

log = logging.getLogger("fastbee.system")

# 出厂默认口令。命中的账号视为未改密。
DEFAULT_PASSWORDS = frozenset({"admin123", "123456"})


def _message(error: BaseException) -> str | None:
    """e.getMessage(): the text of the exceptions the port raises, null for the others."""
    return getattr(error, "message", None)


def getNowDate() -> dt.datetime:
    """DateUtils.getNowDate(): the current instant, as the GMT+8 wall clock the driver writes."""
    return dt.datetime.now(DB_TZ).replace(tzinfo=None)


class SysLoginService:
    def __init__(self) -> None:
        self.tokenService = container.bean("com.fastbee.framework.web.service.TokenService")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")
        self.userDetailsServiceImpl = container.bean(
            "com.fastbee.framework.web.service.UserDetailsServiceImpl"
        )
        self.passwordService = container.bean("com.fastbee.framework.web.service.SysPasswordService")

    def login(
        self,
        username: str | None,
        password: str | None,
        code: str | None,
        uuid: str | None,
        language: str | None,
    ) -> str:
        """登录验证: the session token."""
        self.validateCaptcha(username, code, uuid)
        self.loginPreCheck(username, password)
        authentication = None
        try:
            authenticationToken = UsernamePasswordAuthenticationToken(username, password)
            AuthenticationContextHolder.setContext(authenticationToken)
            # UserDetailsServiceImpl.loadUserByUsername runs inside authenticate
            authentication = authenticate(authenticationToken)
        except Exception as error:
            if isinstance(error, BadCredentialsException):
                me().execute(
                    AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("user.password.not.match"))
                )
                raise UserPasswordNotMatchException() from None
            me().execute(AsyncFactory.recordLogininfor(username, LOGIN_FAIL, _message(error)))
            raise ServiceException(_message(error)) from error
        finally:
            AuthenticationContextHolder.clearContext()
        me().execute(AsyncFactory.recordLogininfor(username, LOGIN_SUCCESS, message("user.login.success")))
        loginUser = authentication.getPrincipal()
        loginUser.language = language
        self.recordLoginInfo(loginUser.userId)
        self.warnIfDefaultPassword(loginUser, password)
        return self.tokenService.createToken(loginUser)  # 生成token

    def isDefaultPassword(self, rawPassword: str | None) -> bool:
        """登录使用的口令是否为出厂默认口令"""
        return rawPassword is not None and rawPassword in DEFAULT_PASSWORDS

    def warnIfDefaultPassword(self, loginUser: Any, rawPassword: str | None) -> None:
        if not self.isDefaultPassword(rawPassword) or password_policy.isDemoAccount(loginUser):
            return
        log.warning(
            "账号 %s 使用出厂默认口令，当前会话仅允许完成改密和退出，请立即更换。", loginUser.username
        )

    def socialLogin(self, username: str | None, password: str | None, language: str | None) -> str:
        """第三方验证后调用登录方法"""
        authentication = None
        try:
            authentication = authenticate(UsernamePasswordAuthenticationToken(username, password))
        except Exception as error:
            if isinstance(error, BadCredentialsException):
                me().execute(
                    AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("user.password.not.match"))
                )
                raise UserPasswordNotMatchException() from None
            me().execute(AsyncFactory.recordLogininfor(username, LOGIN_FAIL, _message(error)))
            raise ServiceException(_message(error)) from error
        me().execute(AsyncFactory.recordLogininfor(username, LOGIN_SUCCESS, message("user.login.success")))
        loginUser = authentication.getPrincipal()
        self.recordLoginInfo(loginUser.userId)
        loginUser.language = language
        return self.tokenService.createToken(loginUser)

    def redirectLogin(self, username: str | None, encodePwd: str | None, language: str | None) -> str:
        """三方跳转登录认证方法"""
        user = self.userService.selectUserByUserName(username)
        if string_utils.isNull(user):
            raise ServiceException("登录用户：" + string_utils.nvl(username, "null") + " 不存在")
        elif "2" == user.delFlag:
            raise ServiceException("对不起，您的账号：" + string_utils.nvl(username, "null") + " 已被删除")
        elif "1" == user.status:
            raise ServiceException("对不起，您的账号：" + string_utils.nvl(username, "null") + " 已被停用")
        self.passwordService.socialValidate(user, encodePwd)  # 重写验证方法
        me().execute(AsyncFactory.recordLogininfor(username, LOGIN_SUCCESS, message("user.login.success")))
        loginUser = self.userDetailsServiceImpl.createLoginUser(user)
        self.recordLoginInfo(loginUser.userId)
        loginUser.language = language
        return self.tokenService.createToken(loginUser)

    def validateCaptcha(self, username: str | None, code: str | None, uuid: str | None) -> None:
        """校验验证码"""
        if self.configService.selectCaptchaEnabled():
            verifyKey = CAPTCHA_CODE_KEY + string_utils.nvl(uuid, "")
            captcha = self.redisCache.getCacheObject(verifyKey)
            if captcha is None:
                me().execute(
                    AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("user.jcaptcha.expire"))
                )
                raise CaptchaExpireException()
            self.redisCache.deleteObject(verifyKey)
            if code is None:  # code.equalsIgnoreCase(captcha) on a null code
                raise JavaError(None)
            if code.lower() != str(captcha).lower():
                me().execute(
                    AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("user.jcaptcha.error"))
                )
                raise CaptchaException()

    def loginPreCheck(self, username: str | None, password: str | None) -> None:
        """登录前置校验"""
        if string_utils.isEmpty(username) or string_utils.isEmpty(password):  # 用户名或密码为空 错误
            me().execute(AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("not.null")))
            raise UserNotExistsException()
        if (
            len(password) < PASSWORD_MIN_LENGTH or len(password) > PASSWORD_MAX_LENGTH
        ):  # 密码如果不在指定范围内 错误
            me().execute(
                AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("user.password.not.match"))
            )
            raise UserPasswordNotMatchException()
        if (
            len(username) < USERNAME_MIN_LENGTH or len(username) > USERNAME_MAX_LENGTH
        ):  # 用户名不在指定范围内 错误
            me().execute(
                AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("user.password.not.match"))
            )
            raise UserPasswordNotMatchException()
        blackStr = self.configService.selectConfigByKey("sys.login.blackIPList")  # IP黑名单校验
        if ip_utils.isMatchedIp(blackStr, ip_utils.current_ip()):
            me().execute(AsyncFactory.recordLogininfor(username, LOGIN_FAIL, message("login.blocked")))
            raise BlackListException()

    def recordLoginInfo(self, userId: int | None) -> None:
        """记录登录信息"""
        sysUser = SysUser()
        sysUser.userId = userId
        sysUser.loginIp = ip_utils.current_ip()
        sysUser.loginDate = getNowDate()
        self.userService.updateUserProfile(sysUser)
