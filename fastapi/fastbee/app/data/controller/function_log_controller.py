"""com.fastbee.data.controller.FunctionLogController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/FunctionLogController.java):
设备服务下发日志."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.function_log import FunctionLog
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class FunctionLogController(BaseController):
    def __init__(self) -> None:
        self.functionLogService = container.bean("com.fastbee.iot.service.IFunctionLogService")

    def list(self, functionLog: FunctionLog) -> TableDataInfo:  # 查询设备服务下发日志列表
        self.startPage()
        return self.getDataTable(self.functionLogService.selectFunctionLogList(functionLog))

    def export(self, response, functionLog: FunctionLog) -> None:  # 导出设备服务下发日志列表
        rows = self.functionLogService.selectFunctionLogList(functionLog)
        ExcelUtil(FunctionLog).exportExcel(response, rows, "设备服务下发日志数据")

    def getInfo(self, id: int) -> AjaxResult:  # noqa: N802, A002  # 获取设备服务下发日志详细信息
        return AjaxResult.success(self.functionLogService.selectFunctionLogById(id))

    def add(self, functionLog: FunctionLog) -> AjaxResult:  # 新增设备服务下发日志
        return self.toAjax(self.functionLogService.insertFunctionLog(functionLog))

    def edit(self, functionLog: FunctionLog) -> AjaxResult:  # 修改设备服务下发日志
        return self.toAjax(self.functionLogService.updateFunctionLog(functionLog))

    def remove(self, ids: list) -> AjaxResult:  # 删除设备服务下发日志
        return self.toAjax(self.functionLogService.deleteFunctionLogByIds(ids))
