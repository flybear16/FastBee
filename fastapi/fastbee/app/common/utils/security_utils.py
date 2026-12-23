"""com.fastbee.common.utils.SecurityUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/SecurityUtils.java).

The login user is the request context's login_user, which stands for the authentication
Spring keeps in its SecurityContextHolder.  The password encoder is Spring Security 5.7.12's
BCryptPasswordEncoder, as measured against its jar in tests/test_security_oracle.py:
"""

from __future__ import annotations

import logging
import re
from typing import Any

import bcrypt

from fastbee.app.common.constant.constants import ALL_PERMISSION, SUPER_ADMIN
from fastbee.app.common.constant.http_status import UNAUTHORIZED
from fastbee.app.common.utils import string_utils
from fastbee.web import context
from fastbee.web.errors import JavaError, ServiceException
from fastbee.web.text import simple_match

log = logging.getLogger("fastbee.security")

# BCryptPasswordEncoder.BCRYPT_PATTERN
_BCRYPT = re.compile(r"\A\$2(a|y|b)?\$(\d\d)\$[./0-9A-Za-z]{53}")


class Authentication:
    """The security context's Authentication; the principal is the LoginUser."""

    __slots__ = ("principal",)

    def __init__(self, principal: Any):
        self.principal = principal


# ---------------------------------------------------------------- password


def encryptPassword(password: str | None) -> str:
    """new BCryptPasswordEncoder().encode(password): strength 10, $2a, the first 72 bytes of the UTF-8
    text.  A null password is an IllegalArgumentException; the empty string is hashed."""
    if password is None:
        raise JavaError("rawPassword cannot be null", "java.lang.IllegalArgumentException")
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt(rounds=10, prefix=b"2a")).decode()


def matchesPassword(rawPassword: str | None, encodedPassword: str | None) -> bool:
    """new BCryptPasswordEncoder().matches(raw, encoded): false for an empty or non-BCrypt hash, an
    IllegalArgumentException for a null password; every other failure inside BCrypt also reads as false."""
    if rawPassword is None:
        raise JavaError("rawPassword cannot be null", "java.lang.IllegalArgumentException")
    if encodedPassword is not None and len(encodedPassword) != 0:
        if not _BCRYPT.match(encodedPassword):
            log.warning("Encoded password does not look like BCrypt")
            return False
        if encodedPassword.startswith("$2$"):
            # a hash from the algorithm before 2a: Spring clears the first password byte at the end of
            # hashpw, which fails for an empty password; any other password cannot match a hash this
            # encoder ever wrote
            if rawPassword == "":
                raise JavaError("0", "java.lang.ArrayIndexOutOfBoundsException")
            return False
        try:
            return bcrypt.checkpw(rawPassword.encode("utf-8")[:72], encodedPassword.encode("utf-8"))
        except ValueError:
            log.warning("Exception while parsing password", exc_info=True)
            return False
    log.warning("Empty encoded password")
    return False


# ---------------------------------------------------------------- request


def getAuthentication() -> Authentication | None:
    ctx = context.current()
    return None if ctx is None or ctx.login_user is None else Authentication(ctx.login_user)


def getLoginUser() -> Any:
    try:
        return getAuthentication().principal
    except AttributeError:
        raise ServiceException("获取用户信息异常", UNAUTHORIZED)


def getUserId() -> int | None:
    try:
        return getLoginUser().userId
    except Exception:
        raise ServiceException("获取用户ID异常", UNAUTHORIZED)


def getDeptId() -> int | None:
    try:
        return getLoginUser().deptId
    except Exception:
        raise ServiceException("获取部门ID异常", UNAUTHORIZED)


def getUsername() -> str:
    try:
        return getLoginUser().username
    except Exception:
        raise ServiceException("获取用户账户异常", UNAUTHORIZED)


def getLanguage() -> str:
    try:
        language = getLoginUser().language
        return "en-US" if string_utils.isEmpty(language) else language
    except Exception:
        return "en-US"


def isAdmin(userId: int | None) -> bool:
    return userId is not None and 1 == userId


def hasPermi(permission: str) -> bool:
    return hasPermiIn(getLoginUser().permissions, permission)


def _null_is_npe(collection: Any) -> Any:
    if collection is None:  # a stream over a null collection is a NullPointerException
        raise JavaError(None)
    return collection


def hasPermiIn(authorities: Any, permission: str | None) -> bool:
    """SecurityUtils.hasPermi(Collection<String>, String): '*'-patterns are matched, '*:*:*' passes everything."""
    return any(
        string_utils.hasText(x) and (ALL_PERMISSION == x or simple_match(x, permission))
        for x in _null_is_npe(authorities)
    )


def hasRole(role: str) -> bool:
    roleList = getLoginUser().user.roles
    roles = {sysRole.roleKey for sysRole in roleList}
    return hasRoleIn(roles, role)


def hasRoleIn(roles: Any, role: str | None) -> bool:
    return any(
        string_utils.hasText(x) and (SUPER_ADMIN == x or simple_match(x, role)) for x in _null_is_npe(roles)
    )
