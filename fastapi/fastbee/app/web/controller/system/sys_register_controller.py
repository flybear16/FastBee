"""com.fastbee.web.controller.system.SysRegisterController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysRegisterController.java):
the public registration form, refused as a whole while the sys.account.registerUser parameter is
not "true"."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult


class SysRegisterController(BaseController):
    def __init__(self) -> None:
        self.registerService = container.bean("com.fastbee.framework.web.service.SysRegisterService")
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")

    def register(self, user) -> AjaxResult:
        """注册账号"""
        if "true" != self.configService.selectConfigByKey("sys.account.registerUser"):
            return self.error(message("sysRegister.fail.not.enable.register"))
        msg = self.registerService.register(user)
        return self.success() if string_utils.isEmpty(msg) else self.error(msg)
