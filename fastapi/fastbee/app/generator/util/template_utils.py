"""com.fastbee.generator.util.VelocityUtils (springboot/fastbee-plugs/fastbee-generator/src/main/java/com/fastbee/generator/util/VelocityUtils.java):
the values a template sees, the templates a table renders with and the file each goes to.

The template keys stay the Java ones (``vm/java/domain.java.vm`` ...): the front-end's preview
page reads the tab label and the highlighting language off them, and it only knows how to
highlight java, xml, vue, javascript and sql.  The six backend templates render Python; see
templates/vm/java/.
"""

from __future__ import annotations

import keyword
import re

from fastbee.app.common.constant import gen_constants as GenConstants
from fastbee.app.common.utils import date_utils as DateUtils
from fastbee.app.common.utils import string_utils as StringUtils
from fastbee.app.framework.mybatis.helper import data_base_helper as DataBaseHelper
from fastbee.app.generator.domain.gen_table import GenTable
from fastbee.app.generator.domain.gen_table_column import GenTableColumn
from fastbee.fastjson import get_string, loads
from fastbee.web.errors import NullPointerException
from fastbee.web.jackson import java_hash_order

DEFAULT_PARENT_MENU_ID = "3"

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def prepareContext(genTable: GenTable) -> dict:  # noqa: N802
    """设置模板变量信息"""
    packageName = genTable.packageName
    moduleName = genTable.moduleName
    businessName = genTable.businessName
    tplCategory = genTable.tplCategory
    functionName = genTable.functionName

    context: dict = {}
    context["tplCategory"] = genTable.tplCategory
    context["tableName"] = genTable.tableName
    context["functionName"] = functionName if StringUtils.isNotEmpty(functionName) else "【请填写功能名称】"
    context["ClassName"] = genTable.className
    context["className"] = StringUtils.uncapitalize(genTable.className)
    context["moduleName"] = genTable.moduleName
    context["BusinessName"] = StringUtils.capitalize(genTable.businessName)
    context["businessName"] = genTable.businessName
    context["basePackage"] = getPackagePrefix(packageName)
    context["packageName"] = packageName
    context["author"] = genTable.functionAuthor
    context["datetime"] = DateUtils.getDate()
    context["pkColumn"] = genTable.pkColumn
    context["importList"] = getImportList(genTable)
    context["permissionPrefix"] = getPermissionPrefix(moduleName, businessName)
    context["columns"] = genTable.columns
    context["table"] = genTable
    context["dicts"] = getDicts(genTable)
    setMenuVelocityContext(context, genTable)
    if GenConstants.TPL_TREE == tplCategory:
        setTreeVelocityContext(context, genTable)
    if GenConstants.TPL_SUB == tplCategory:
        setSubVelocityContext(context, genTable)
    # what the Python templates name things after (GenTableColumn.readConverterExp() is a plain
    # method of the Java bean, so it reaches the templates as a function)
    context["pyPackage"] = python_module(packageName)
    context["pyModule"] = _snake(genTable.className)
    domains = [(context["pyModule"], genTable.className)]
    if GenConstants.TPL_SUB == tplCategory and genTable.subTable is not None:
        context["pySubPackage"] = python_module(genTable.subTable.packageName)
        context["pySubModule"] = _snake(genTable.subTable.className)
        domains.append((context["pySubModule"], genTable.subTable.className))
    context["pyDomains"] = sorted(domains)
    context["pyStamps"] = any(
        column.javaField in ("createTime", "updateTime") for column in genTable.columns or []
    )
    context["pyName"] = python_name
    context["pyType"] = python_type
    context["pyComment"] = python_comment
    context["pyStr"] = python_literal
    context["readConverterExp"] = read_converter_exp
    return context


_KEYWORDS = frozenset(keyword.kwlist) | {"None", "True", "False"}


def python_name(name: str | None) -> str:
    """A Java identifier as a Python one: the same, unless it is a keyword or not an identifier
    (``class`` becomes ``class_``, a name starting with a digit gets a leading underscore)."""
    text = name or ""
    if not text:
        return "_"
    cleaned = "".join(char if char.isalnum() or char == "_" else "_" for char in text)
    if cleaned[0].isdigit():
        cleaned = "_" + cleaned
    if cleaned in _KEYWORDS:
        cleaned += "_"
    return cleaned


_PY_TYPES = {
    "String": "str",
    "Integer": "int",
    "Long": "int",
    "Short": "int",
    "Double": "float",
    "Float": "float",
    "BigDecimal": "Decimal",
    "Date": "dt.datetime",
    "Boolean": "bool",
}


def python_type(java_type: str | None) -> str:
    """The annotation the port's gen_domain.py gives a Java type."""
    return _PY_TYPES.get(java_type or "", "Any")


def read_converter_exp(column: GenTableColumn) -> str | None:
    """GenTableColumn.readConverterExp(): ``0=男,1=女`` out of ``（0男 1女）`` in the comment."""
    remarks = StringUtils.substringBetween(column.columnComment, "（", "）")
    if not StringUtils.isNotEmpty(remarks):
        return column.columnComment
    parts = []
    for value in remarks.split(" "):
        if value:
            parts.append(f"{value[0]}={value[1:]},")
    return "".join(parts)[:-1]


def setMenuVelocityContext(context: dict, genTable: GenTable) -> None:  # noqa: N802
    paramsObj = loads(genTable.options)  # noqa: N815
    context["parentMenuId"] = getParentMenuId(paramsObj)


def setTreeVelocityContext(context: dict, genTable: GenTable) -> None:  # noqa: N802
    paramsObj = loads(genTable.options)  # noqa: N815
    context["treeCode"] = getTreecode(paramsObj)
    context["treeParentCode"] = getTreeParentCode(paramsObj)
    context["treeName"] = getTreeName(paramsObj)
    context["expandColumn"] = getExpandColumn(genTable)
    if paramsObj is not None and GenConstants.TREE_PARENT_CODE in paramsObj:
        context["tree_parent_code"] = get_string(paramsObj, GenConstants.TREE_PARENT_CODE)
    if paramsObj is not None and GenConstants.TREE_NAME in paramsObj:
        context["tree_name"] = get_string(paramsObj, GenConstants.TREE_NAME)


def setSubVelocityContext(context: dict, genTable: GenTable) -> None:  # noqa: N802
    subTable = genTable.subTable
    subTableName = genTable.subTableName
    subTableFkName = genTable.subTableFkName
    if genTable.subTable is None:  # getClassName() is asked of nothing
        raise NullPointerException(None)
    subClassName = genTable.subTable.className
    subTableFkClassName = StringUtils.convertToCamelCase(subTableFkName)

    context["subTable"] = subTable
    context["subTableName"] = subTableName
    context["subTableFkName"] = subTableFkName
    context["subTableFkClassName"] = subTableFkClassName
    context["subTableFkclassName"] = StringUtils.uncapitalize(subTableFkClassName)
    context["subClassName"] = subClassName
    context["subclassName"] = StringUtils.uncapitalize(subClassName)
    context["subImportList"] = getImportList(genTable.subTable)


def getTemplateList(tplCategory: str | None, dataName: str | None) -> list[str]:  # noqa: N802
    """获取模板信息"""
    templates = [
        "vm/java/domain.java.vm",
        "vm/java/mapper.java.vm",
        "vm/java/service.java.vm",
        "vm/java/serviceImpl.java.vm",
        "vm/java/controller.java.vm",
        "vm/xml/mapper.xml.vm",
    ]
    if DataBaseHelper.isOracle(dataName):
        templates.append("vm/sql/oracle/sql.vm")
    elif DataBaseHelper.isPostgerSql(dataName):
        templates.append("vm/sql/postgres/sql.vm")
    elif DataBaseHelper.isSqlServer(dataName):
        templates.append("vm/sql/sqlserver/sql.vm")
    elif DataBaseHelper.isDm(dataName):
        templates.append("vm/sql/dameng/sql.vm")
    else:
        templates.append("vm/sql/sql.vm")
    templates.append("vm/js/api.js.vm")
    if GenConstants.TPL_CRUD == tplCategory:
        templates.append("vm/vue/index.vue.vm")
    elif GenConstants.TPL_TREE == tplCategory:
        templates.append("vm/vue/index-tree.vue.vm")
    elif GenConstants.TPL_SUB == tplCategory:
        templates.append("vm/vue/index.vue.vm")
        templates.append("vm/java/sub-domain.java.vm")
    return templates


def getFileName(template: str, genTable: GenTable) -> str:  # noqa: N802
    """获取文件名.  The Java sources of the generator land in ``main/java``; the Python ones the
    port writes go under its own package root, ``com.fastbee.iot`` being ``fastbee/app/iot``, and
    its mapper XML under ``mapper_xml``."""
    packageName = genTable.packageName or ""
    moduleName = genTable.moduleName
    className = genTable.className
    businessName = genTable.businessName

    pyPath = python_path(packageName)
    pyModule = _snake(className)
    vuePath = "vue"

    fileName = ""
    if "domain.java.vm" in template:
        fileName = f"{pyPath}/domain/{pyModule}.py"
    if "sub-domain.java.vm" in template and StringUtils.equals(GenConstants.TPL_SUB, genTable.tplCategory):
        fileName = f"{pyPath}/domain/{_snake(genTable.subTable.className)}.py"
    elif "mapper.java.vm" in template:
        fileName = f"{pyPath}/mapper/{pyModule}_mapper.py"
    elif "service.java.vm" in template:
        fileName = f"{pyPath}/service/i_{pyModule}_service.py"
    elif "serviceImpl.java.vm" in template:
        fileName = f"{pyPath}/service/impl/{pyModule}_service_impl.py"
    elif "controller.java.vm" in template:
        fileName = f"{pyPath}/controller/{pyModule}_controller.py"
    elif "mapper.xml.vm" in template:
        fileName = f"mapper_xml/{moduleName}/{className}Mapper.xml"
    elif "sql.vm" in template:
        fileName = f"{businessName}Menu.sql"
    elif "api.js.vm" in template:
        fileName = f"{vuePath}/api/{moduleName}/{businessName}.js"
    elif "index.vue.vm" in template or "index-tree.vue.vm" in template:
        fileName = f"{vuePath}/views/{moduleName}/{businessName}/index.vue"
    return fileName


def getPackagePrefix(packageName: str | None) -> str | None:  # noqa: N802
    """获取包前缀"""
    if packageName is None:
        return None
    return StringUtils.substring(packageName, 0, packageName.rfind("."))


def python_parts(packageName: str | None) -> list[str]:
    """The Python package path of a Java one: ``com.fastbee.iot`` is ``fastbee.app.iot`` here;
    any other prefix is kept whole under the port's root."""
    parts = (packageName or "").split(".")
    if parts[:2] == ["com", "fastbee"]:
        parts = parts[2:]
    return ["fastbee", "app", *(part for part in parts if part)]


def python_path(packageName: str | None) -> str:
    """The package as a directory, for file names."""
    return "/".join(python_parts(packageName))


def python_module(packageName: str | None) -> str:
    """The package as Python names it in imports."""
    return ".".join(python_parts(packageName))


def python_literal(text: str | None) -> str:
    """A value as a Python string literal."""
    return repr(text if text is not None else "")


def python_comment(text: str | None) -> str:
    """A comment text for one ``#`` line of Python: line breaks folded, as a database comment
    with several lines would otherwise continue as code."""
    return " ".join((text or "").splitlines()).strip()


def _snake(name: str | None) -> str:
    return _CAMEL.sub("_", name or "").lower()


def getImportList(genTable: GenTable | None) -> list[str]:  # noqa: N802
    """根据列类型获取导入包"""
    columns = genTable.columns if genTable is not None else None
    subGenTable = genTable.subTable if genTable is not None else None
    importList: list[str] = []  # noqa: N806
    if subGenTable is not None:
        importList.append("java.util.List")
    for column in columns or []:
        if not column.superColumn and GenConstants.TYPE_DATE == column.javaType:
            for item in ("java.util.Date", "com.fasterxml.jackson.annotation.JsonFormat"):
                if item not in importList:
                    importList.append(item)
        elif not column.superColumn and GenConstants.TYPE_BIGDECIMAL == column.javaType:
            if "java.math.BigDecimal" not in importList:
                importList.append("java.math.BigDecimal")
    return importList


def getDicts(genTable: GenTable) -> str:  # noqa: N802
    """根据列类型获取字典组"""
    columns = genTable.columns
    dicts: list[str] = []
    addDicts(dicts, columns)
    if genTable.subTable is not None:
        subColumns = genTable.subTable.columns
        addDicts(dicts, subColumns)
    return ", ".join(java_hash_order(dicts))


def addDicts(dicts: list[str], columns: list[GenTableColumn]) -> None:  # noqa: N802
    """添加字典列表"""
    for column in columns:
        if (
            not column.superColumn
            and StringUtils.isNotEmpty(column.dictType)
            and StringUtils.equalsAny(
                column.htmlType, GenConstants.HTML_SELECT, GenConstants.HTML_RADIO, GenConstants.HTML_CHECKBOX
            )
        ):
            item = "'" + column.dictType + "'"
            if item not in dicts:
                dicts.append(item)


def getPermissionPrefix(moduleName: str | None, businessName: str | None) -> str | None:  # noqa: N802
    """获取权限前缀"""
    return StringUtils.format("{}:{}", moduleName, businessName)


def getParentMenuId(paramsObj) -> str | None:  # noqa: N802
    """获取上级菜单ID字段"""
    if (
        paramsObj is not None
        and GenConstants.PARENT_MENU_ID in paramsObj
        and StringUtils.isNotEmpty(get_string(paramsObj, GenConstants.PARENT_MENU_ID))
    ):
        return get_string(paramsObj, GenConstants.PARENT_MENU_ID)
    return DEFAULT_PARENT_MENU_ID


def getTreecode(paramsObj) -> str:  # noqa: N802
    """获取树编码"""
    if paramsObj is not None and GenConstants.TREE_CODE in paramsObj:
        return StringUtils.toCamelCase(get_string(paramsObj, GenConstants.TREE_CODE))
    return ""


def getTreeParentCode(paramsObj) -> str:  # noqa: N802
    """获取树父编码"""
    if paramsObj is not None and GenConstants.TREE_PARENT_CODE in paramsObj:
        return StringUtils.toCamelCase(get_string(paramsObj, GenConstants.TREE_PARENT_CODE))
    return ""


def getTreeName(paramsObj) -> str:  # noqa: N802
    """获取树名称"""
    if paramsObj is not None and GenConstants.TREE_NAME in paramsObj:
        return StringUtils.toCamelCase(get_string(paramsObj, GenConstants.TREE_NAME))
    return ""


def getExpandColumn(genTable: GenTable) -> int:  # noqa: N802
    """获取需要在哪一列上面显示展开按钮"""
    paramsObj = loads(genTable.options)  # noqa: N815
    treeName = get_string(paramsObj, GenConstants.TREE_NAME)  # NullPointerException without options
    num = 0
    for column in genTable.columns:
        if column.list:
            num += 1
            if column.columnName == treeName:
                break
    return num
