"""tools/xlsx_capture.py: what the harness sees in an Excel export, and what it tells apart."""

import io
import re
import sys
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import conformance  # noqa: E402
import xlsx_capture  # noqa: E402


def export(*, bold: bool = True, width: int = 4280) -> bytes:
    """A sheet as ExcelUtil writes one: a bold header over a thin grey grid, Arial 10."""
    wb = Workbook()
    ws = wb.active
    ws.title = "参数数据"
    ws.column_dimensions["A"].width = width / 256
    ws.column_dimensions["B"].width = width / 256
    thin = Side(style="thin", color=Color(indexed=22))
    grid = Border(left=thin, right=thin, top=thin, bottom=thin)
    for column, name in enumerate(("参数主键", "参数名称"), 1):
        cell = ws.cell(row=1, column=column, value=name)
        cell.font = Font(name="Arial", size=10, bold=bold, color=Color(indexed=9))
        cell.fill = PatternFill(patternType="solid", fgColor=Color(indexed=22), bgColor=Color(indexed=64))
        cell.border = grid
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.number_format = "@"
    ws.row_dimensions[1].height = 14
    ws.cell(row=2, column=1, value=1).number_format = "General"
    ws.cell(row=2, column=2, value="是")
    ws.row_dimensions[2].height = 14
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_an_export_is_captured_by_what_it_shows():
    sheet = xlsx_capture.capture(export())["sheets"][0]
    assert sheet["name"] == "参数数据"
    assert sheet["widths"] == {"1": 4280, "2": 4280}
    assert sheet["rows"]["1"]["height"] == 280
    header, data = sheet["rows"]["1"]["cells"]["1"], sheet["rows"]["2"]["cells"]
    assert (header["type"], header["value"], header["format"]) == ("s", "参数主键", "@")
    assert header["font"] == ("Arial", 10.0, True, ("indexed", 9))
    assert header["fill"] == ("solid", ("indexed", 22), ("indexed", 64))
    assert header["border"][0] == ("thin", ("indexed", 22))
    assert header["align"] == ("center", "center", False)
    assert (data["1"]["type"], data["1"]["value"]) == ("n", 1)
    assert (data["2"]["type"], data["2"]["value"]) == ("s", "是")


def test_two_saves_of_one_sheet_captures_the_same_and_a_style_change_shows():
    assert conformance.first_diff(xlsx_capture.capture(export()), xlsx_capture.capture(export())) is None
    assert conformance.first_diff(xlsx_capture.capture(export()), xlsx_capture.capture(export(bold=False)))
    assert "widths" in conformance.first_diff(
        xlsx_capture.capture(export()), xlsx_capture.capture(export(width=6000))
    )


def test_only_a_spreadsheet_response_is_read_as_one():
    assert xlsx_capture.is_xlsx(b"PK\x03\x04rest")
    assert not xlsx_capture.is_xlsx(b"")
    assert not xlsx_capture.is_xlsx(b'{"code":200}')


def with_empty_string_cells() -> tuple[bytes, bytes]:
    """One sheet with a cell set to "" as openpyxl saves it, and the same with POI's markup."""
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "ID"
    ws["B1"] = ""
    ws["B1"].number_format = "@"
    out = io.BytesIO()
    wb.save(out)
    openpyxl_form, poi_form = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as source:
        for target, rewrite in ((openpyxl_form, False), (poi_form, True)):
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                for part in source.namelist():
                    data = source.read(part)
                    if rewrite and part == "xl/worksheets/sheet1.xml":
                        data, count = re.subn(
                            rb'(<c [^>]*t="inlineStr") */>', rb"\1><is><t></t></is></c>", data
                        )
                        assert count == 1
                    archive.writestr(part, data)
    return openpyxl_form.getvalue(), poi_form.getvalue()


def test_an_empty_string_cell_reads_the_same_however_it_was_written():
    openpyxl_form, poi_form = with_empty_string_cells()
    assert openpyxl_form != poi_form
    one, two = (
        xlsx_capture.capture(openpyxl_form)["sheets"][0]["rows"],
        xlsx_capture.capture(poi_form)["sheets"][0]["rows"],
    )
    assert conformance.first_diff(one, two) is None
    assert (one["1"]["cells"]["2"]["type"], one["1"]["cells"]["2"]["value"]) == ("s", "")
