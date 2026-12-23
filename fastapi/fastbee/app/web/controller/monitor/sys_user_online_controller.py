"""com.fastbee.web.controller.monitor.SysUserOnlineController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/monitor/SysUserOnlineController.java):
the sessions cached under login_tokens:, newest first, filtered by address and name, and the
forceLogout that drops one of them."""

from __future__ import annotations

from fastbee.app.common.constant.cache_constants import LOGIN_TOKEN_KEY
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysUserOnlineController(BaseController):
    def __init__(self) -> None:
        self.userOnlineService = container.bean("com.fastbee.system.service.ISysUserOnlineService")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def list(self, ipaddr: str | None, userName: str | None) -> TableDataInfo:
        keys = self.redisCache.keys(LOGIN_TOKEN_KEY + "*")
        userOnlineList = []
        for key in keys:
            user = self.redisCache.getCacheObject(key)
            if string_utils.isNotEmpty(ipaddr) and string_utils.isNotEmpty(userName):
                userOnlineList.append(self.userOnlineService.selectOnlineByInfo(ipaddr, userName, user))
            elif string_utils.isNotEmpty(ipaddr):
                userOnlineList.append(self.userOnlineService.selectOnlineByIpaddr(ipaddr, user))
            elif string_utils.isNotEmpty(userName) and string_utils.isNotNull(user.user):
                userOnlineList.append(self.userOnlineService.selectOnlineByUserName(userName, user))
            else:
                userOnlineList.append(self.userOnlineService.loginUserToUserOnline(user))
        userOnlineList.reverse()
        userOnlineList = [online for online in userOnlineList if online is not None]
        return self.getDataTable(userOnlineList)

    def forceLogout(self, tokenId: str) -> AjaxResult:  # noqa: N802
        self.redisCache.deleteObject(LOGIN_TOKEN_KEY + tokenId)
        return self.success()
