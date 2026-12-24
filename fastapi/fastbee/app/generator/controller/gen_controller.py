"""com.fastbee.generator.controller.GenController (springboot/fastbee-plugs/fastbee-generator/src/main/java/com/fastbee/generator/controller/GenController.java):
代码生成 操作处理."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.page import TableSupport
from fastbee.app.common.utils import string_utils as StringUtils
from fastbee.app.framework.mybatis.helper import data_base_helper as DataBaseHelper
from fastbee.app.generator.domain.gen_table import GenTable
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, HashMap, TableDataInfo


class GenController(BaseController):
    def __init__(self) -> None:
        self.genTableService = container.bean("com.fastbee.generator.service.IGenTableService")
        self.genTableColumnService = container.bean("com.fastbee.generator.service.IGenTableColumnService")

    def genList(self, genTable: GenTable) -> TableDataInfo:  # noqa: N802  # 查询代码生成列表
        self.startPage()
        return self.getDataTable(self.genTableService.selectGenTableList(genTable))

    def getInfo(self, tableId: int) -> AjaxResult:  # noqa: N802  # 修改代码生成业务
        table = self.genTableService.selectGenTableById(tableId)
        tables = self.genTableService.selectGenTableAll()
        columns = self.genTableColumnService.selectGenTableColumnListByTableId(tableId)
        return self.success(HashMap(info=table, rows=columns, tables=tables))

    def dataList(self, genTable: GenTable) -> TableDataInfo:  # noqa: N802  # 查询数据库列表
        pageDomain = TableSupport.buildPageRequest()
        return self.genTableService.selectDbTableList(genTable, pageDomain)

    def columnList(self, tableId: int | None) -> TableDataInfo:  # noqa: N802  # 查询数据表字段列表
        # tableId is a request parameter, not the path variable: the Java method has no @PathVariable
        dataInfo = TableDataInfo()
        columns = self.genTableColumnService.selectGenTableColumnListByTableId(tableId)
        dataInfo.rows = columns
        dataInfo.total = len(columns)
        return dataInfo

    def importTableSave(self, tables: str | None, dataName: str | None) -> AjaxResult:  # noqa: N802  # 导入表结构（保存）
        tableNames = [] if StringUtils.isEmpty(tables) else tables.split(",")  # Convert.toStrArray
        # 查询表信息
        tableList = self.genTableService.selectDbTableListByNames(tableNames, dataName)
        self.genTableService.importGenTable(tableList, dataName)
        return self.success()

    def editSave(self, genTable: GenTable) -> AjaxResult:  # noqa: N802  # 修改保存代码生成业务
        self.genTableService.validateEdit(genTable)
        self.genTableService.updateGenTable(genTable)
        return self.success()

    def remove(self, tableIds: list) -> AjaxResult:  # 删除代码生成
        self.genTableService.deleteGenTableByIds(tableIds)
        return self.success()

    def preview(self, tableId: int) -> AjaxResult:  # 预览代码
        dataMap = self.genTableService.previewCode(tableId)
        return self.success(dataMap)

    def download(self, response, tableName: str) -> None:  # 生成代码（下载方式）
        data = self.genTableService.downloadCode(tableName)
        self._writeZip(response, data)

    def genCode(self, tableName: str) -> AjaxResult:  # noqa: N802  # 生成代码（自定义路径）
        self.genTableService.generatorCode(tableName)
        return self.success()

    def synchDb(self, tableName: str) -> AjaxResult:  # noqa: N802  # 同步数据库
        self.genTableService.synchDb(tableName)
        return self.success()

    def batchGenCode(self, response, tables: str | None) -> None:  # noqa: N802  # 批量生成代码
        tableNames = [] if StringUtils.isEmpty(tables) else tables.split(",")  # Convert.toStrArray
        data = self.genTableService.downloadCode(tableNames)
        self._writeZip(response, data)

    def getCurrentDataSourceNameList(self) -> AjaxResult:  # noqa: N802  # 查询数据源名称列表
        return self.success(DataBaseHelper.getDataSourceNameList())

    def _writeZip(self, response, data: bytes) -> None:  # the private genCode(HttpServletResponse, byte[])
        response.reset()
        response.addHeader("Access-Control-Allow-Origin", "*")
        response.addHeader("Access-Control-Expose-Headers", "Content-Disposition")
        response.setHeader("Content-Disposition", 'attachment; filename="fastbee.zip"')
        response.addHeader("Content-Length", "" + str(len(data)))
        response.setContentType("application/octet-stream; charset=UTF-8")
        response.getOutputStream().write(data)
