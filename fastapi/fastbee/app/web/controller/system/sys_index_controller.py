"""com.fastbee.web.controller.system.SysIndexController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysIndexController.java)."""

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.utils.string_utils import format
from fastbee.web.i18n import message


class SysIndexController:
    def index(self) -> str:
        """访问首页，提示语"""
        return format(message("index.welcome.message"), RuoYiConfig.getName(), RuoYiConfig.getVersion())
