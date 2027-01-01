"""com.fastbee.data.controller.ScriptController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ScriptController.java):
规则引擎脚本."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.script import Script
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class ScriptController(BaseController):
    def __init__(self) -> None:
        self.scriptService = container.bean("com.fastbee.iot.service.IScriptService")

    def list(self, ruleScript: Script) -> TableDataInfo:  # 查询规则引擎脚本列表
        self.startPage()
        return self.getDataTable(self.scriptService.selectRuleScriptList(ruleScript))

    def export(self, response, ruleScript: Script) -> None:  # 导出规则引擎脚本
        rows = self.scriptService.selectRuleScriptList(ruleScript)
        ExcelUtil(Script).exportExcel(response, rows, "规则引擎脚本数据")

    def getInfo(self, scriptId: str) -> AjaxResult:  # noqa: N802  # 获取规则引擎脚本详细信息
        return self.success(self.scriptService.selectRuleScriptById(scriptId))

    def add(self, ruleScript: Script) -> AjaxResult:  # 新增规则引擎脚本
        return self.toAjax(self.scriptService.insertRuleScript(ruleScript))

    def edit(self, ruleScript: Script) -> AjaxResult:  # 修改规则引擎脚本
        return self.toAjax(self.scriptService.updateRuleScript(ruleScript))

    def getScriptLog(self, scriptId: str) -> AjaxResult:  # noqa: N802  # 获取规则引擎脚本日志
        return self.success(self.scriptService.selectRuleScriptLog("script", scriptId))

    def remove(self, scriptIds: list) -> AjaxResult:  # 删除规则引擎脚本
        return self.toAjax(self.scriptService.deleteRuleScriptByIds(scriptIds))

    def validateScript(self, ruleScript: Script) -> AjaxResult:  # noqa: N802  # 验证规则脚本
        return self.scriptService.validateScript(ruleScript)
