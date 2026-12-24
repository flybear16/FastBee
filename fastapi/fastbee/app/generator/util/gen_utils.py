"""com.fastbee.generator.util.GenUtils (springboot/fastbee-plugs/fastbee-generator/src/main/java/com/fastbee/generator/util/GenUtils.java):
what an imported table and its columns start out as."""

from __future__ import annotations

import re

from fastbee.app.common.constant import gen_constants as GenConstants
from fastbee.app.common.utils import string_utils as StringUtils
from fastbee.app.generator.config.gen_config import GenConfig
from fastbee.app.generator.domain.gen_table import GenTable
from fastbee.app.generator.domain.gen_table_column import GenTableColumn


def initTable(genTable: GenTable, operName: str | None) -> None:  # noqa: N802
    """初始化表信息"""
    genTable.className = convertClassName(genTable.tableName)
    genTable.packageName = GenConfig.getPackageName()
    genTable.moduleName = getModuleName(GenConfig.getPackageName())
    genTable.businessName = getBusinessName(genTable.tableName)
    genTable.functionName = replaceText(genTable.tableComment)
    genTable.functionAuthor = GenConfig.getAuthor()
    genTable.createBy = operName


def initColumnField(column: GenTableColumn, table: GenTable) -> None:  # noqa: N802
    """初始化列属性字段"""
    dataType = getDbType(column.columnType)
    columnName = column.columnName
    column.tableId = table.tableId
    column.createBy = table.createBy
    # 设置java字段名
    column.javaField = StringUtils.toCamelCase(columnName)
    # 设置默认类型
    column.javaType = GenConstants.TYPE_STRING
    column.queryType = GenConstants.QUERY_EQ

    if arraysContains(GenConstants.COLUMNTYPE_STR, dataType) or arraysContains(
        GenConstants.COLUMNTYPE_TEXT, dataType
    ):
        # 字符串长度超过500设置为文本域
        columnLength = getColumnLength(column.columnType)
        htmlType = (
            GenConstants.HTML_TEXTAREA
            if columnLength >= 500 or arraysContains(GenConstants.COLUMNTYPE_TEXT, dataType)
            else GenConstants.HTML_INPUT
        )
        column.htmlType = htmlType
    elif arraysContains(GenConstants.COLUMNTYPE_TIME, dataType):
        column.javaType = GenConstants.TYPE_DATE
        column.htmlType = GenConstants.HTML_DATETIME
    elif arraysContains(GenConstants.COLUMNTYPE_NUMBER, dataType):
        column.htmlType = GenConstants.HTML_INPUT

        # 如果是浮点型 统一用BigDecimal
        parts = StringUtils.split(StringUtils.substringBetween(column.columnType, "(", ")"), ",")
        if parts is not None and len(parts) == 2 and int(parts[1]) > 0:
            column.javaType = GenConstants.TYPE_BIGDECIMAL
        # 如果是整形
        elif parts is not None and len(parts) == 1 and int(parts[0]) <= 10:
            column.javaType = GenConstants.TYPE_INTEGER
        # 长整形
        else:
            column.javaType = GenConstants.TYPE_LONG

    # 插入字段（默认所有字段都需要插入）
    column.isInsert = GenConstants.REQUIRE

    # 编辑字段
    if not arraysContains(GenConstants.COLUMNNAME_NOT_EDIT, columnName) and not column.pk:
        column.isEdit = GenConstants.REQUIRE
    # 列表字段
    if not arraysContains(GenConstants.COLUMNNAME_NOT_LIST, columnName) and not column.pk:
        column.isList = GenConstants.REQUIRE
    # 查询字段
    if not arraysContains(GenConstants.COLUMNNAME_NOT_QUERY, columnName) and not column.pk:
        column.isQuery = GenConstants.REQUIRE

    # 查询字段类型
    if StringUtils.endsWithIgnoreCase(columnName, "name"):
        column.queryType = GenConstants.QUERY_LIKE
    # 状态字段设置单选框
    if StringUtils.endsWithIgnoreCase(columnName, "status"):
        column.htmlType = GenConstants.HTML_RADIO
    # 类型&性别字段设置下拉框
    elif StringUtils.endsWithIgnoreCase(columnName, "type") or StringUtils.endsWithIgnoreCase(
        columnName, "sex"
    ):
        column.htmlType = GenConstants.HTML_SELECT
    # 图片字段设置图片上传控件
    elif StringUtils.endsWithIgnoreCase(columnName, "image"):
        column.htmlType = GenConstants.HTML_IMAGE_UPLOAD
    # 文件字段设置文件上传控件
    elif StringUtils.endsWithIgnoreCase(columnName, "file"):
        column.htmlType = GenConstants.HTML_FILE_UPLOAD
    # 内容字段设置富文本控件
    elif StringUtils.endsWithIgnoreCase(columnName, "content"):
        column.htmlType = GenConstants.HTML_EDITOR


def arraysContains(arr: list, targetValue: str | None) -> bool:  # noqa: N802
    """校验数组是否包含指定值"""
    return targetValue in arr


def getModuleName(packageName: str) -> str:  # noqa: N802
    """获取模块名"""
    return packageName[packageName.rfind(".") + 1 :]


def getBusinessName(tableName: str | None) -> str | None:  # noqa: N802
    """获取业务名"""
    if tableName is None:
        return None
    return tableName[tableName.rfind("_") + 1 :]


def convertClassName(tableName: str | None) -> str | None:  # noqa: N802
    """表名转换成Java类名"""
    if GenConfig.getAutoRemovePre() and StringUtils.isNotEmpty(GenConfig.getTablePrefix()):
        tableName = replaceFirst(tableName, StringUtils.split(GenConfig.getTablePrefix(), ","))
    return StringUtils.convertToCamelCase(tableName)


def replaceFirst(replacementm: str | None, searchList: list[str | None] | None) -> str | None:  # noqa: N802
    """批量替换前缀"""
    text = replacementm
    for searchString in searchList or []:
        if replacementm is not None and searchString is not None and replacementm.startswith(searchString):
            text = StringUtils.replaceFirst(replacementm, searchString, "")
            break
    return text


def replaceText(text: str | None) -> str | None:  # noqa: N802
    """关键字替换"""
    if text is None:
        return None
    return re.sub("表|若依", "", text)


def getDbType(columnType: str | None) -> str | None:  # noqa: N802
    """获取数据库类型字段"""
    if columnType is not None and columnType.find("(") > 0:
        return StringUtils.substringBefore(columnType, "(")
    return columnType


def getColumnLength(columnType: str | None) -> int:  # noqa: N802
    """获取字段长度"""
    if columnType is not None and columnType.find("(") > 0:
        return int(StringUtils.substringBetween(columnType, "(", ")"))  # type: ignore[arg-type]
    return 0
