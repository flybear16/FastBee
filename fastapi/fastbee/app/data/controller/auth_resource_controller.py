"""com.fastbee.data.controller.AuthResourceController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/AuthResourceController.java):
the resource server's one answer, a message looked up by its key."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.web.i18n import message


class AuthResourceController(BaseController):
    def findAll(self) -> str:  # noqa: N802  # 查询设备告警列表
        return message("auth.resource.product.query.success")
