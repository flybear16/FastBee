"""ExcelUtil writes the sheet the Java backend writes.

The fixtures are the oracle's own exports, captured from the live Java backend on 2026-12-20.
The beans are read back from each sheet, so the port exports the rows the oracle exported, and
tools/xlsx_capture.py compares the two workbooks cell by cell: type, value, style, column widths,
row heights.
"""

import io
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

from fastbee.app.common.annotation.excel import EXPORT
from fastbee.app.common.core.domain.entity.sys_dict_data import SysDictData
from fastbee.app.common.core.domain.entity.sys_dict_type import SysDictType
from fastbee.app.common.utils.poi.excel_util import XLSX_CONTENT_TYPE, ExcelUtil
from fastbee.app.system.domain.sys_config import SysConfig
from fastbee.web.servlet import HttpServletResponse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import conformance  # noqa: E402
import xlsx_capture  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "excel"
CASES = [
    ("dict_type_oracle.xlsx", SysDictType, "字典类型"),
    ("dict_data_oracle.xlsx", SysDictData, "字典数据"),
    ("config_oracle.xlsx", SysConfig, "参数数据"),
]


def beans_from(clazz: type, content: bytes) -> list:
    """The data rows of the oracle's sheet as beans: every column back into its field, a label
    written through readConverterExp back into its value."""
    sheet = load_workbook(io.BytesIO(content)).active
    attributes = sorted(clazz.__excel__, key=lambda attr: attr.sort)
    beans = []
    for row in list(sheet.iter_rows())[1:]:
        if row[0].value is None:
            continue
        bean = clazz()
        for attr, cell in zip(attributes, row):
            value = cell.value
            if isinstance(value, str) and attr.readConverterExp:
                value = ExcelUtil.reverseByExp(value, attr.readConverterExp, attr.separator)
            setattr(bean, attr.attribute, value)
        beans.append(bean)
    return beans


def export(clazz: type, beans: list, sheet_name: str) -> bytes:
    util = ExcelUtil(clazz)
    util.init(beans, sheet_name, "", EXPORT)
    util.writeSheet()
    out = io.BytesIO()
    util.wb.write(out)
    return out.getvalue()


@pytest.mark.parametrize("name, clazz, sheet_name", CASES)
def test_the_sheet_is_the_java_backend_s(name, clazz, sheet_name):
    content = (FIXTURES / name).read_bytes()
    ours = export(clazz, beans_from(clazz, content), sheet_name)
    assert conformance.first_diff(xlsx_capture.capture(content), xlsx_capture.capture(ours)) is None


def test_export_to_the_response_sets_the_content_type_and_writes_the_workbook():
    content = (FIXTURES / "config_oracle.xlsx").read_bytes()
    response = HttpServletResponse()
    ExcelUtil(SysConfig).exportExcel(response, beans_from(SysConfig, content), "参数数据")
    assert ("Content-Type", XLSX_CONTENT_TYPE + ";charset=utf-8") in response.headers
    assert bytes(response.body)[:2] == b"PK"
    assert (
        conformance.first_diff(xlsx_capture.capture(content), xlsx_capture.capture(bytes(response.body)))
        is None
    )


def test_a_value_starting_with_a_formula_character_gets_a_tab_in_front():
    first, second = SysDictType(), SysDictType()
    first.dictId, first.dictName, first.dictType = 1, "=SUM(A1)", "+1"
    second.dictName, second.dictType = "-1", "@x"
    sheet = xlsx_capture.capture(export(SysDictType, [first, second], "字典类型"))["sheets"][0]
    row = sheet["rows"]["2"]["cells"]
    assert [row[column]["value"] for column in ("1", "2", "3")] == [1, "\t=SUM(A1)", "\t+1"]
    assert [row[column]["type"] for column in ("1", "2", "3")] == ["n", "s", "s"]
    assert [sheet["rows"]["3"]["cells"][column]["value"] for column in ("2", "3")] == ["\t-1", "\t@x"]


def test_convert_by_expression():
    convert = ExcelUtil.convertByExp
    assert convert("0", "0=正常,1=停用", ",") == "正常"
    assert convert("Y", "Y=是,N=否", ",") == "是"
    assert convert("2", "0=正常,1=停用", ",") == ""
    assert convert("0,1", "0=正常,1=停用", ",") == "正常,停用"
    assert (
        convert("1,0,2", "0=正常,1=停用", ",") == "正常,停用"
    )  # the labels follow the expression, not the values
    assert ExcelUtil.reverseByExp("正常", "0=正常,1=停用", ",") == "0"


def test_import_reads_the_header_and_the_rows():
    """POI's cell values: a whole number is read as the text of its integer part, then becomes a
    Long for a Long field; the columns follow the header names."""
    from fastbee.app.system.domain.sys_translate import SysTranslate

    stream = io.BytesIO((FIXTURES / "translate_import.xlsx").read_bytes())
    rows = ExcelUtil(SysTranslate).importExcel(stream)
    assert [(row.id, row.zh_CN, row.en_US) for row in rows] == [
        (1, "男-导入", "Male imported"),
        (2, "女-导入", "Female imported"),
        (29, "显示-导入", "Show imported"),
    ]
