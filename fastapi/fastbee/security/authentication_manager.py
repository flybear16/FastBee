"""org.springframework.security.authentication.ProviderManager over DaoAuthenticationProvider, the
way FastBee wires a login: a UsernamePasswordAuthenticationToken goes in, the LoginUser comes out.

DaoAuthenticationProvider (Spring Security 5.7.12) reads the user through UserDetailsServiceImpl,
checks the account, then the password with the same BCryptPasswordEncoder, and builds the
authenticated token.  Its messages come from Spring Security's bundles in the request's locale.
"""

from __future__ import annotations

from fastbee.app.common.utils.security_utils import matchesPassword
from fastbee.security.authentication import UsernamePasswordAuthenticationToken
from fastbee.web import container, context
from fastbee.web.i18n import system_locale


class AuthenticationException(Exception):
    """org.springframework.security.core.AuthenticationException: a message and a class name."""

    def __init__(self, message: str | None = None, java_class: str = __name__):
        super().__init__(message)
        self.message = message
        self.java_class = java_class


class BadCredentialsException(AuthenticationException):
    def __init__(self, message: str | None = None):
        super().__init__(message, "org.springframework.security.authentication.BadCredentialsException")


class InternalAuthenticationServiceException(AuthenticationException):
    def __init__(self, message: str | None):
        super().__init__(
            message, "org.springframework.security.authentication.InternalAuthenticationServiceException"
        )


class _AccountStatusException(AuthenticationException):
    _KEY = ""

    def __init__(self):
        super().__init__(
            security_message(self._KEY), f"org.springframework.security.authentication.{type(self).__name__}"
        )


class LockedException(_AccountStatusException):
    _KEY = "locked"


class DisabledException(_AccountStatusException):
    _KEY = "disabled"


class AccountExpiredException(_AccountStatusException):
    _KEY = "expired"


class CredentialsExpiredException(_AccountStatusException):
    _KEY = "credentialsExpired"


class UsernameNotFoundException(AuthenticationException):
    def __init__(self, message: str | None = None):
        super().__init__(message, "org.springframework.security.core.userdetails.UsernameNotFoundException")


# Spring Security's messages.properties and messages_zh_CN.properties, for the keys the provider uses
_MESSAGES = {
    "zh": {
        "badCredentials": "用户名或密码错误",
        "credentialsExpired": "用户凭证已过期",
        "disabled": "用户已失效",
        "expired": "用户帐号已过期",
        "locked": "用户帐号已被锁定",
    },
    "": {
        "badCredentials": "Bad credentials",
        "credentialsExpired": "User credentials have expired",
        "disabled": "User is disabled",
        "expired": "User account has expired",
        "locked": "User account is locked",
    },
}


def security_message(key: str) -> str:
    """SpringSecurityMessageSource.getMessage("AbstractUserDetailsAuthenticationProvider." + key, ...) in the request's locale."""
    ctx = context.current()
    locale = ctx.locale if ctx is not None and ctx.locale is not None else system_locale()
    return _MESSAGES["zh" if str(locale).lower().startswith("zh") else ""][key]


def _message(error: BaseException) -> str | None:
    """e.getMessage(): the text of the exceptions the port raises, null for the others."""
    return getattr(error, "message", None)


def authenticate(authentication: UsernamePasswordAuthenticationToken) -> UsernamePasswordAuthenticationToken:
    """ProviderManager.authenticate for the one provider FastBee registers."""
    username = "NONE_PROVIDED" if authentication.principal is None else authentication.getName()
    try:  # retrieveUser
        user = container.bean("com.fastbee.framework.web.service.UserDetailsServiceImpl").loadUserByUsername(
            username
        )
        if user is None:
            raise InternalAuthenticationServiceException(
                "UserDetailsService returned null, which is an interface contract violation"
            )
    except UsernameNotFoundException:
        raise BadCredentialsException(
            security_message("badCredentials")
        ) from None  # hideUserNotFoundExceptions
    except InternalAuthenticationServiceException:
        raise
    except Exception as error:  # whatever loadUserByUsername threw, wrapped with its message
        raise InternalAuthenticationServiceException(_message(error)) from error
    if not user.accountNonLocked:  # preAuthenticationChecks
        raise LockedException()
    if not user.enabled:
        raise DisabledException()
    if not user.accountNonExpired:
        raise AccountExpiredException()
    if authentication.credentials is None:  # additionalAuthenticationChecks
        raise BadCredentialsException(security_message("badCredentials"))
    if not matchesPassword(authentication.credentials, user.password):
        raise BadCredentialsException(security_message("badCredentials"))
    if not user.credentialsNonExpired:  # postAuthenticationChecks
        raise CredentialsExpiredException()
    result = UsernamePasswordAuthenticationToken(
        user, authentication.credentials
    )  # createSuccessAuthentication
    result.authenticated = True
    return result
