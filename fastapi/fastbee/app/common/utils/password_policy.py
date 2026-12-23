"""com.fastbee.common.utils.PasswordPolicy (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/PasswordPolicy.java).

A login whose stored password is still admin123 or 123456 must change it before anything else;
the HTTP layer keeps the list of paths that stay open meanwhile (allowedWhileChanging).
"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils.security_utils import matchesPassword


def isDefault(raw: str | None) -> bool:
    return "admin123" == raw or "123456" == raw


def isDemoAccount(login: Any) -> bool:
    return (
        login is not None
        and login.user is not None
        and not login.user.admin
        and "fastbee" == login.user.userName
    )


def requiresChange(login: Any) -> bool:
    """True when the account must change its password first.  Decides it once per login and
    remembers the answer in login.needChangePwd, as the Java code does."""
    if login is None or login.user is None:
        return True
    if isDemoAccount(login):
        login.needChangePwd = False
        return False
    if login.needChangePwd is None:
        password = login.user.password
        login.needChangePwd = (
            password is None or matchesPassword("admin123", password) or matchesPassword("123456", password)
        )
    return login.needChangePwd is True


def allowedWhileChanging(method: str, path: str) -> bool:
    get_open = "GET" == method and (
        "/getInfo" == path or "/getRouters" == path or "/system/user/profile" == path
    )
    put_open = "PUT" == method and "/system/user/profile/updatePwd" == path
    post_open = "POST" == method and "/logout" == path
    return get_open or put_open or post_open
