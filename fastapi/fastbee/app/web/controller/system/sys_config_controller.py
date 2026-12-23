"""com.fastbee.web.controller.system.SysConfigController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysConfigController.java):
the parameters, a CRUD list behind @PreAuthorize with an Excel export and a Redis cache."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.sys_config import SysConfig
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysConfigController(BaseController):
    def __init__(self) -> None:
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")

    def list(self, config: SysConfig) -> TableDataInfo:
        self.startPage()
        rows = self.configService.selectConfigList(config)
        return self.getDataTable(rows)

    def export(self, response, config: SysConfig) -> None:
        rows = self.configService.selectConfigList(config)
        ExcelUtil(SysConfig).exportExcel(response, rows, "参数数据")

    def getInfo(self, configId: int) -> AjaxResult:
        return self.success(self.configService.selectConfigById(configId))

    def getConfigKey(self, configKey: str) -> AjaxResult:
        return self.success(self.configService.selectConfigByKey(configKey))

    def add(self, config: SysConfig) -> AjaxResult:
        if not self.configService.checkConfigKeyUnique(config):
            return self.error(
                string_utils.format(message("sysConfig.add.param.fail.name.exist"), config.configName)
            )
        config.createBy = self.getUsername()
        return self.toAjax(self.configService.insertConfig(config))

    def edit(self, config: SysConfig) -> AjaxResult:
        if not self.configService.checkConfigKeyUnique(config):
            return self.error(
                string_utils.format(message("sysConfig.update.param.fail.name.exist"), config.configName)
            )
        config.updateBy = self.getUsername()
        return self.toAjax(self.configService.updateConfig(config))

    def remove(self, configIds: list) -> AjaxResult:
        self.configService.deleteConfigByIds(configIds)
        return self.success()

    def refreshCache(self) -> AjaxResult:
        self.configService.resetConfigCache()
        return self.success()
