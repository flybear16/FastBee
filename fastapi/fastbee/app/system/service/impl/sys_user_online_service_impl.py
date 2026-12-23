"""com.fastbee.system.service.impl.SysUserOnlineServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysUserOnlineServiceImpl.java):
an online user is a LoginUser cached under login_tokens:<token>, narrowed here to a SysUserOnline
or dropped by the address and name filters."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import string_utils
from fastbee.app.system.domain.sys_user_online import SysUserOnline


class SysUserOnlineServiceImpl:
    def selectOnlineByIpaddr(self, ipaddr: str | None, user: Any) -> SysUserOnline | None:
        if string_utils.equals(ipaddr, user.ipaddr):
            return self.loginUserToUserOnline(user)
        return None

    def selectOnlineByUserName(self, userName: str | None, user: Any) -> SysUserOnline | None:
        if string_utils.equals(userName, user.username):
            return self.loginUserToUserOnline(user)
        return None

    def selectOnlineByInfo(self, ipaddr: str | None, userName: str | None, user: Any) -> SysUserOnline | None:
        if string_utils.equals(ipaddr, user.ipaddr) and string_utils.equals(userName, user.username):
            return self.loginUserToUserOnline(user)
        return None

    def loginUserToUserOnline(self, user: Any) -> SysUserOnline | None:
        if string_utils.isNull(user) or string_utils.isNull(user.user):
            return None
        sysUserOnline = SysUserOnline()
        sysUserOnline.tokenId = user.token
        sysUserOnline.userName = user.username
        sysUserOnline.ipaddr = user.ipaddr
        sysUserOnline.loginLocation = user.loginLocation
        sysUserOnline.browser = user.browser
        sysUserOnline.os = user.os
        sysUserOnline.loginTime = user.loginTime
        if string_utils.isNotNull(user.user.dept):
            sysUserOnline.deptName = user.user.dept.deptName
        return sysUserOnline
