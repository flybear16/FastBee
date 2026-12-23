"""com.fastbee.framework.manager.factory.AsyncFactory (springboot/fastbee-framework/src/main/java/com/fastbee/framework/manager/factory/AsyncFactory.java).

recordLogininfor reads the client from the request that is current when it is called, and returns
the task AsyncManager runs later: it writes the login log row.  recordOper is the task the log
aspect queues: it writes the operation log row.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fastbee.app.common.constant.constants import FAIL, LOGIN_FAIL, LOGIN_SUCCESS, LOGOUT, REGISTER, SUCCESS
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.ip import address_utils, ip_utils
from fastbee.app.system.domain.sys_logininfor import SysLogininfor
from fastbee.useragent import parse_user_agent_string
from fastbee.web import container, context

sys_user_logger = logging.getLogger("fastbee.sys-user")


def getBlock(value: Any) -> str:
    """LogUtils.getBlock: "[value]" around a value that is not blank."""
    return "" if string_utils.isBlank(value) else f"[{value}]"


class AsyncFactory:
    @staticmethod
    def recordLogininfor(
        username: str | None, status: str | None, message: str | None, *args: Any
    ) -> Callable[[], None]:
        userAgent = parse_user_agent_string(context.require().request.getHeader("User-Agent"))
        ip = ip_utils.current_ip()

        def run() -> None:
            address = address_utils.getRealAddressByIP(ip)
            sys_user_logger.info(
                "".join([getBlock(ip), address, getBlock(username), getBlock(status), getBlock(message)]),
                *args,
            )
            logininfor = SysLogininfor()
            logininfor.userName = username
            logininfor.ipaddr = ip
            logininfor.loginLocation = address
            logininfor.browser = userAgent.browser.name
            logininfor.os = userAgent.operatingSystem.name
            logininfor.msg = message
            if string_utils.equalsAny(status, LOGIN_SUCCESS, LOGOUT, REGISTER):
                logininfor.status = SUCCESS
            elif LOGIN_FAIL == status:
                logininfor.status = FAIL
            container.bean("com.fastbee.system.service.ISysLogininforService").insertLogininfor(logininfor)

        return run

    @staticmethod
    def recordOper(operLog: Any) -> Callable[[], None]:
        def run() -> None:
            operLog.operLocation = address_utils.getRealAddressByIP(operLog.operIp)
            container.bean("com.fastbee.system.service.ISysOperLogService").insertOperlog(operLog)

        return run
