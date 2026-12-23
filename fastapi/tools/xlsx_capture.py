"""What an Excel response holds, for the conformance harness.

Apache POI and openpyxl write different bytes for the same sheet, so an export is compared by
what a spreadsheet program shows: the sheets, their column widths, merged regions and row
heights, and every cell's type, value and style.  Both sides are read back with openpyxl.

Widths are kept in POI's unit (1/256 of a character) and heights in twips (1/20 of a point),
the units the writer sets, so ``16.72`` and ``16.71875`` do not differ by rounding.
"""

from __future__ import annotations

import io

from openpyxl import load_workbook

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def is_xlsx(content: bytes) -> bool:
    """A body that starts like an OOXML package.  The content type is not trusted: an export that
    failed after it was set has no workbook in it."""
    return content[:2] == b"PK"


def _color(color) -> tuple | None:
    if color is None:
        return None
    kind = color.type
    if kind == "indexed":
        return ("indexed", color.indexed)
    if kind == "rgb":
        return ("rgb", color.rgb)
    if kind == "theme":
        return ("theme", color.theme, repr(color.tint))
    return (kind,) if kind else None


def _side(side) -> tuple:
    return (side.style, _color(side.color))


def _cell(cell) -> dict:
    font, fill, border, align = cell.font, cell.fill, cell.border, cell.alignment
    kind, value = cell.data_type, cell.value
    if kind == "inlineStr":
        # POI writes an empty inline string as <is><t></t></is>, openpyxl as a bare <c t="inlineStr"/>
        # and reads that back with no value: both are a string cell without text
        kind, value = "s", value or ""
    return {
        "type": kind,
        "value": value,
        "format": cell.number_format,
        "font": (font.name, font.sz, bool(font.b), _color(font.color)),
        "fill": (fill.patternType, _color(fill.fgColor), _color(fill.bgColor)),
        "border": (_side(border.left), _side(border.right), _side(border.top), _side(border.bottom)),
        "align": (align.horizontal, align.vertical, bool(align.wrap_text)),
    }


def _sheet(ws) -> dict:
    widths = {
        str(dim.min): int(round(dim.width * 256))  # keys as text: a recorded baseline goes through JSON
        for dim in ws.column_dimensions.values()
        if dim.width is not None
    }
    rows: dict[str, dict] = {}
    for row in ws.iter_rows():
        cells = {str(cell.column): _cell(cell) for cell in row if cell.value is not None or cell.has_style}
        if cells:
            height = ws.row_dimensions[row[0].row].height if row else None
            rows[str(row[0].row)] = {"height": None if height is None else int(round(height * 20)), "cells": cells}
    return {
        "name": ws.title,
        "state": ws.sheet_state,
        "widths": widths,
        "merged": sorted((r.min_row, r.min_col, r.max_row, r.max_col) for r in ws.merged_cells.ranges),
        "validations": len(ws.data_validations.dataValidation),
        "rows": rows,
    }


def capture(content: bytes) -> dict:
    """The workbook in a response body: its sheets, with every cell that has a value or a style."""
    workbook = load_workbook(io.BytesIO(content))
    try:
        return {"sheets": [_sheet(ws) for ws in workbook.worksheets]}
    finally:
        workbook.close()
