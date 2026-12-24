"""com.fastbee.generator.service.impl.GenTableServiceImpl (springboot/fastbee-plugs/fastbee-generator/src/main/java/com/fastbee/generator/service/GenTableServiceImpl.java):
业务 服务层实现: the imported tables, the database's own table list, and the code rendered
from them.

The database's tables and columns come from ``information_schema``, as anyline's
``ServiceProxy.metadata()`` reads them for the Java backend (tools/oracle fixtures in
tests/fixtures/gen show what that yields)."""

from __future__ import annotations

import io
import logging
import os
import zipfile
from collections import OrderedDict
from typing import Any

from fastbee.app.common.constant import gen_constants as GenConstants
from fastbee.app.common.core.page import PageDomain, page_of
from fastbee.app.common.utils import string_utils as StringUtils
from fastbee.app.common.utils.security_utils import getUsername
from fastbee.app.framework.mybatis.helper import data_base_helper as DataBaseHelper
from fastbee.app.generator.domain.gen_table import GenTable
from fastbee.app.generator.domain.gen_table_column import GenTableColumn
from fastbee.app.generator.util import gen_utils as GenUtils
from fastbee.app.generator.util import metadata
from fastbee.app.generator.util import template_utils as VelocityUtils
from fastbee.app.generator.util.velocity import Template
from fastbee.fastjson import dumps, get_string, loads
from fastbee.mybatis.tx import transactional
from fastbee.settings import RESOURCES
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException, get_message
from fastbee.web.i18n import message
from fastbee.web.jackson import TableDataInfo

log = logging.getLogger("fastbee.GenTableServiceImpl")

TABLE_IGNORE = ("sj_", "act_", "flw_", "gen_")
_TEMPLATES = RESOURCES.parent / "app" / "generator" / "templates"


class GenTableServiceImpl:
    def __init__(self) -> None:
        self.genTableMapper = container.bean("com.fastbee.generator.mapper.GenTableMapper")
        self.genTableColumnMapper = container.bean("com.fastbee.generator.mapper.GenTableColumnMapper")
        self.identifierGenerator = container.bean(
            "com.baomidou.mybatisplus.core.incrementer.IdentifierGenerator"
        )

    def selectGenTableById(self, id: int | None) -> GenTable | None:  # noqa: N802, A002
        """查询业务信息"""
        genTable = self.genTableMapper.selectGenTableById(id)
        self.setTableFromOptions(genTable)
        return genTable

    def selectGenTableList(self, genTable: GenTable) -> list:  # noqa: N802
        """查询业务列表"""
        return self.genTableMapper.selectGenTableList(genTable)

    def selectDbTableList(self, genTable: GenTable, pageDomain: PageDomain) -> TableDataInfo:  # noqa: N802
        """查询据库列表"""
        data_base_helper_source(genTable.dataName)
        # 获取查询条件
        tableName = genTable.tableName
        tableComment = genTable.tableComment

        tables_map = metadata.tables()
        if not tables_map:
            return TableDataInfo.build()
        tableNames = self.genTableMapper.selectTableNameList(genTable.dataName)
        tableArrays = tableNames if tableNames else []
        # 过滤并转换表格数据
        tables: list[GenTable] = []
        for row in tables_map.values():
            if StringUtils.containsAnyIgnoreCase(row["name"], *TABLE_IGNORE):
                continue
            if tableNames and StringUtils.equalsAnyIgnoreCase(row["name"], *tableArrays):
                continue
            name_matches = (
                StringUtils.containsIgnoreCase(row["name"], tableName)
                if StringUtils.isNotBlank(tableName)
                else True
            )
            comment_matches = (
                StringUtils.containsIgnoreCase(row["comment"], tableComment)
                if StringUtils.isNotBlank(tableComment)
                else True
            )
            if not (name_matches and comment_matches):
                continue
            gen = GenTable()
            gen.tableName = row["name"]
            gen.tableComment = row["comment"]
            gen.createTime = row["create_time"]
            gen.updateTime = row["update_time"]
            tables.append(gen)
        current, size = pageDomain.build()
        # 手动分页 set数据
        return TableDataInfo.build(rows=page_of(current - 1, size, tables), total=len(tables))

    def selectDbTableListByNames(self, tableNames, dataName) -> list[GenTable]:  # noqa: N802
        """查询据库列表"""
        data_base_helper_source(dataName)
        tableNameSet = set(tableNames)
        tables_map = metadata.tables()

        if not tables_map:
            return []

        tableList = [
            row
            for row in tables_map.values()
            if not StringUtils.containsAnyIgnoreCase(row["name"], *TABLE_IGNORE)
            and row["name"] in tableNameSet
        ]

        if not tableList:
            return []
        out: list[GenTable] = []
        for row in tableList:
            gen = GenTable()
            gen.dataName = dataName
            gen.tableName = row["name"]
            gen.tableComment = row["comment"]
            gen.createTime = row["create_time"]
            gen.updateTime = row["update_time"]
            out.append(gen)
        return out

    def selectGenTableAll(self) -> list:  # noqa: N802
        """查询所有表信息"""
        return self.genTableMapper.selectGenTableAll()

    @transactional
    def updateGenTable(self, genTable: GenTable) -> None:  # noqa: N802
        """修改业务"""
        options = dumps(genTable.getParams(), class_names=False)
        genTable.options = options
        row = self.genTableMapper.updateGenTable(genTable)
        if row > 0:
            if genTable.columns is None:
                raise NullPointerException(None)
            for cenTableColumn in genTable.columns:
                self.genTableColumnMapper.updateGenTableColumn(cenTableColumn)

    @transactional
    def deleteGenTableByIds(self, tableIds) -> None:  # noqa: N802
        """删除业务对象"""
        self.genTableMapper.deleteGenTableByIds(tableIds)
        self.genTableColumnMapper.deleteGenTableColumnByIds(tableIds)

    @transactional
    def importGenTable(self, tableList, dataName) -> None:  # noqa: N802
        """导入表结构"""
        operName = getUsername()
        try:
            for table in tableList:
                tableName = table.tableName
                GenUtils.initTable(table, operName)
                row = self.genTableMapper.insert(table)
                if row > 0:
                    # 保存列信息
                    genTableColumns = self.selectDbTableColumnsByName(tableName, dataName)
                    saveColumns: list[GenTableColumn] = []
                    for column in genTableColumns:
                        GenUtils.initColumnField(column, table)
                        saveColumns.append(column)

                    if saveColumns:
                        self.genTableColumnMapper.batchInsert(saveColumns)
        except Exception as e:
            raise ServiceException(StringUtils.format(message("import.fail.[{}]"), get_message(e)))

    def selectDbTableColumnsByName(self, tableName: str, dataName) -> list[GenTableColumn]:  # noqa: N802
        """根据表名称查询列信息"""
        data_base_helper_source(dataName)
        columns = metadata.columns(tableName)
        tableColumns: list[GenTableColumn] = []
        for column in columns.values():
            tableColumn = GenTableColumn()
            tableColumn.isPk = str(column["primary_key"]).lower()
            tableColumn.columnName = column["name"]
            tableColumn.columnComment = column["comment"]
            tableColumn.columnType = column["type_name"].lower()
            tableColumn.sort = column["position"]
            tableColumn.isRequired = "1" if column["nullable"] == 0 else "0"
            tableColumn.isIncrement = "0" if column["auto_increment"] == -1 else "1"
            tableColumns.append(tableColumn)
        return tableColumns

    def previewCode(self, tableId: int | None) -> "OrderedDict[str, str]":  # noqa: N802
        """预览代码"""
        data_map: OrderedDict[str, str] = OrderedDict()
        # 查询表信息
        table = self.genTableMapper.selectGenTableById(tableId)

        menuIds: list[int] = []
        for _ in range(6):
            menuIds.append(self.identifierGenerator.nextId(None))
        if table is None:  # setMenuIds() is asked of nothing
            raise NullPointerException(None)
        table.menuIds = menuIds
        # 设置主子表信息
        self.setSubTable(table)
        # 设置主键列信息
        self.setPkColumn(table)

        context = VelocityUtils.prepareContext(table)

        # 获取模板列表
        templates = VelocityUtils.getTemplateList(table.tplCategory, table.dataName)
        for template in templates:
            # 渲染模板
            data_map[template] = _render(template, context)
        return data_map

    def downloadCode(self, tableName) -> bytes:  # noqa: N802
        """生成代码（下载方式）"""
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            names = [tableName] if isinstance(tableName, str) else list(tableName)
            for name in names:
                self._zipCode(name, archive)
        return output.getvalue()

    def generatorCode(self, tableName: str) -> None:  # noqa: N802
        """生成代码（自定义路径）: the backend files written under the table's gen path."""
        table, context, templates = self._prepared(tableName)
        for template in templates:
            if not StringUtils.containsAny(
                template, "sql.vm", "api.js.vm", "index.vue.vm", "index-tree.vue.vm"
            ):
                # 渲染模板
                text = _render(template, context)
                try:
                    path = getGenPath(table, template)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write(text)
                except OSError:
                    raise ServiceException(
                        message("genTable.template.rendering.fail", table.tableName)
                    ) from None

    def _zipCode(self, tableName: str, archive: zipfile.ZipFile) -> None:  # noqa: N802
        """The private generatorCode(String, ZipOutputStream): the table's files into the zip."""
        _table, context, templates = self._prepared(tableName)
        for template in templates:
            # 渲染模板
            text = _render(template, context)
            try:
                # 添加到zip
                archive.writestr(
                    zipfile.ZipInfo(VelocityUtils.getFileName(template, _table)), text.encode("utf-8")
                )
            except OSError:
                log.error("渲染模板失败，表名：%s", _table.tableName)

    def _prepared(self, tableName: str) -> tuple[GenTable, dict, list[str]]:
        """查询表信息, with its sub table and primary key set, and what its templates need."""
        table = self.genTableMapper.selectGenTableByName(tableName)
        if table is None:  # setSubTable() is asked of nothing
            raise NullPointerException(None)
        # 设置主子表信息
        self.setSubTable(table)
        # 设置主键列信息
        self.setPkColumn(table)
        context = VelocityUtils.prepareContext(table)
        # 获取模板列表
        return table, context, VelocityUtils.getTemplateList(table.tplCategory, table.dataName)

    def synchDb(self, tableName: str) -> None:  # noqa: N802
        """同步数据库"""
        table = self.genTableMapper.selectGenTableByName(tableName)
        if table is None:  # getColumns() is asked of nothing
            raise NullPointerException(None)
        tableColumns = table.columns
        tableColumnMap = {column.columnName: column for column in tableColumns}

        dbTableColumns = self.genTableColumnMapper.selectDbTableColumnsByName(tableName)
        if StringUtils.isEmpty(dbTableColumns):
            raise ServiceException(message("genTable.data.sync.fail.original.table.not.exist"))
        dbTableColumnNames = [column.columnName for column in dbTableColumns]

        for column in dbTableColumns:
            GenUtils.initColumnField(column, table)
            if column.columnName in tableColumnMap:
                prevColumn = tableColumnMap[column.columnName]
                column.columnId = prevColumn.columnId
                if column.list:
                    # 如果是列表，继续保留查询方式/字典类型选项
                    column.dictType = prevColumn.dictType
                    column.queryType = prevColumn.queryType
                if (
                    StringUtils.isNotEmpty(prevColumn.isRequired)
                    and not column.pk
                    and (column.insert or column.edit)
                    and (column.usableColumn or not column.superColumn)
                ):
                    # 如果是(新增/修改&非主键/非忽略及父属性)，继续保留必填/显示类型选项
                    column.isRequired = prevColumn.isRequired
                    column.htmlType = prevColumn.htmlType
                self.genTableColumnMapper.updateGenTableColumn(column)
            else:
                self.genTableColumnMapper.insertGenTableColumn(column)

        delColumns = [column for column in tableColumns if column.columnName not in dbTableColumnNames]
        if delColumns:
            self.genTableColumnMapper.deleteGenTableColumns(delColumns)

    def validateEdit(self, genTable: GenTable) -> None:  # noqa: N802
        """修改保存参数校验"""
        if GenConstants.TPL_TREE == genTable.tplCategory:
            options = dumps(genTable.getParams(), class_names=False)
            paramsObj = loads(options)  # noqa: N815
            if StringUtils.isEmpty(get_string(paramsObj, GenConstants.TREE_CODE)):
                raise ServiceException(message("genTable.tree.code.field.cannot.empty"))
            elif StringUtils.isEmpty(get_string(paramsObj, GenConstants.TREE_PARENT_CODE)):
                raise ServiceException(message("genTable.tree.parent.code.field.cannot.empty"))
            elif StringUtils.isEmpty(get_string(paramsObj, GenConstants.TREE_NAME)):
                raise ServiceException(message("genTable.tree.name.field.cannot.empty"))
            elif GenConstants.TPL_SUB == genTable.tplCategory:
                if StringUtils.isEmpty(genTable.subTableName):
                    raise ServiceException(message("genTable.relate.child.table.name.cannot.empty"))
                elif StringUtils.isEmpty(genTable.subTableFkName):
                    raise ServiceException(
                        message("genTable.child.table.relate.foreign.key.name.cannot.empty")
                    )

    def setPkColumn(self, table: GenTable) -> None:  # noqa: N802
        """设置主键列信息"""
        for column in table.columns:
            if column.pk:
                table.pkColumn = column
                break
        if table.pkColumn is None:
            table.pkColumn = _first(table.columns)
        if GenConstants.TPL_SUB == table.tplCategory:
            for column in table.subTable.columns:
                if column.pk:
                    table.subTable.pkColumn = column
                    break
            if table.subTable.pkColumn is None:
                table.subTable.pkColumn = _first(table.subTable.columns)

    def setSubTable(self, table: GenTable) -> None:  # noqa: N802
        """设置主子表信息"""
        subTableName = table.subTableName
        if StringUtils.isNotEmpty(subTableName):
            table.subTable = self.genTableMapper.selectGenTableByName(subTableName)

    def setTableFromOptions(self, genTable: GenTable | None) -> None:  # noqa: N802
        """设置代码生成其他选项值"""
        if genTable is None:  # getOptions() is asked of nothing
            raise NullPointerException(None)
        paramsObj = loads(genTable.options)  # noqa: N815
        if paramsObj is not None:
            genTable.treeCode = get_string(paramsObj, GenConstants.TREE_CODE)
            genTable.treeParentCode = get_string(paramsObj, GenConstants.TREE_PARENT_CODE)
            genTable.treeName = get_string(paramsObj, GenConstants.TREE_NAME)
            genTable.parentMenuId = get_string(paramsObj, GenConstants.PARENT_MENU_ID)
            genTable.parentMenuName = get_string(paramsObj, GenConstants.PARENT_MENU_NAME)


def data_base_helper_source(dataName) -> str:  # noqa: N802
    """@DS("#..."): the datasource a method switches to before it reads metadata.  An unknown
    name falls back to the primary (``strict: false``); the port has the primary alone."""
    return DataBaseHelper.requireReachable(dataName)


def _first(columns) -> GenTableColumn:
    if columns is None:
        raise NullPointerException(None)
    if not columns:
        raise IndexError("Index: 0, Size: 0")
    return columns[0]


def _render(template: str, context: dict[str, Any]) -> str:
    return Template(_TEMPLATES.joinpath(template).read_text(encoding="utf-8")).merge(context)


def getGenPath(table: GenTable, template: str) -> str:  # noqa: N802
    """获取代码生成地址"""
    genPath = table.genPath
    if StringUtils.equals(genPath, "/"):
        return os.sep.join([os.getcwd(), "src", VelocityUtils.getFileName(template, table)])
    return os.sep.join([genPath, VelocityUtils.getFileName(template, table)])
