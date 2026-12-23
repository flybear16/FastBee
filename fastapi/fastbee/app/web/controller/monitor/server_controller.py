"""com.fastbee.web.controller.monitor.ServerController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/monitor/ServerController.java):
the host as com.fastbee.framework.web.domain.Server reads it."""

from __future__ import annotations

from fastbee.app.framework.web.domain.server import Server
from fastbee.web.jackson import AjaxResult


class ServerController:
    def getInfo(self) -> AjaxResult:  # noqa: N802
        server = Server()
        server.copyTo()
        return AjaxResult.success(server)
