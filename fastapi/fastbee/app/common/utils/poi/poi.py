"""The slice of Apache POI's usermodel that ExcelUtil writes a sheet with, on openpyxl.

A style is one object shared by every cell it was set on, as in POI: changing it afterwards
changes all of them.  The workbook is saved as .xlsx through openpyxl, so the bytes are not
POI's (POI's own differ between its versions); what a spreadsheet program shows of the sheet is
the same, and that is what the conformance harness compares (``tools/xlsx_capture.py``).
"""

from __future__ import annotations

import io
import zipfile
from enum import Enum
from typing import Any

from openpyxl import Workbook as _Workbook
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.styles.colors import Color
from openpyxl.styles.fonts import Font as _Font  # poi.Font below is POI's
from openpyxl.utils import get_column_letter
from openpyxl.utils.indexed_list import IndexedList

SHEET_SIZE = 65536  # Workbook: rows a sheet holds before ExcelUtil opens the next one


class IndexedColors(Enum):
    AUTOMATIC = 64
    BLACK = 8
    WHITE = 9
    RED = 10
    GREY_25_PERCENT = 22
    GREY_50_PERCENT = 23
    GREY_80_PERCENT = 63

    @property
    def index(self) -> int:
        return self.value

    def getIndex(self) -> int:  # noqa: N802
        return self.value


class HorizontalAlignment(Enum):
    GENERAL = "general"
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    FILL = "fill"
    JUSTIFY = "justify"
    CENTER_SELECTION = "centerSelection"
    DISTRIBUTED = "distributed"


class VerticalAlignment(Enum):
    TOP = "top"
    CENTER = "center"
    BOTTOM = "bottom"
    JUSTIFY = "justify"
    DISTRIBUTED = "distributed"


class BorderStyle(Enum):
    NONE = None
    THIN = "thin"
    MEDIUM = "medium"
    DASHED = "dashed"
    DOTTED = "dotted"
    THICK = "thick"
    DOUBLE = "double"
    HAIR = "hair"
    MEDIUM_DASHED = "mediumDashed"
    DASH_DOT = "dashDot"
    MEDIUM_DASH_DOT = "mediumDashDot"
    DASH_DOT_DOT = "dashDotDot"
    SLANTED_DASH_DOT = "slantDashDot"
    MEDIUM_DASH_DOT_DOT = "mediumDashDotDot"


class FillPatternType(Enum):
    NO_FILL = "none"
    SOLID_FOREGROUND = "solid"
    SOLID_BACKGROUND = "solid"
    DARK_GRAY = "darkGray"
    MEDIUM_GRAY = "mediumGray"
    LIGHT_GRAY = "lightGray"
    DARK_HORIZONTAL = "darkHorizontal"
    DARK_VERTICAL = "darkVertical"
    DARK_DOWN = "darkDown"
    DARK_UP = "darkUp"
    DARK_GRID = "darkGrid"
    DARK_TRELLIS = "darkTrellis"
    LIGHT_HORIZONTAL = "lightHorizontal"
    LIGHT_VERTICAL = "lightVertical"
    LIGHT_DOWN = "lightDown"
    LIGHT_UP = "lightUp"
    LIGHT_GRID = "lightGrid"
    LIGHT_TRELLIS = "lightTrellis"


class CellRangeAddress:
    def __init__(self, firstRow: int, lastRow: int, firstCol: int, lastCol: int):  # noqa: N803
        self.firstRow, self.lastRow, self.firstCol, self.lastCol = firstRow, lastRow, firstCol, lastCol


class CellRangeAddressList:
    def __init__(self):
        self.ranges: list[CellRangeAddress] = []

    def addCellRangeAddress(self, firstRow: int, lastRow: int, firstCol: int, lastCol: int) -> None:  # noqa: N803
        self.ranges.append(CellRangeAddress(firstRow, lastRow, firstCol, lastCol))


class DataValidationConstraint:
    def __init__(self, kind: str, formula: str):
        self.kind, self.formula = kind, formula  # "list" with quoted values, or "custom"


class DataValidation:
    def __init__(self, constraint: DataValidationConstraint, regions: CellRangeAddressList):
        self.constraint, self.regions = constraint, regions
        self.promptTitle: str | None = None
        self.prompt: str | None = None
        self.showPromptBox = False
        self.suppressDropDownArrow = False
        self.showErrorBox = False

    def createPromptBox(self, title: str, text: str) -> None:  # noqa: N802
        self.promptTitle, self.prompt = title, text

    def setShowPromptBox(self, show: bool) -> None:  # noqa: N802
        self.showPromptBox = show

    def setSuppressDropDownArrow(self, suppress: bool) -> None:  # noqa: N802
        self.suppressDropDownArrow = suppress

    def setShowErrorBox(self, show: bool) -> None:  # noqa: N802
        self.showErrorBox = show


class DataValidationHelper:
    """XSSFDataValidationHelper: an explicit list becomes a quoted, comma-joined formula."""

    def createExplicitListConstraint(self, textlist: list[str]) -> DataValidationConstraint:  # noqa: N803
        return DataValidationConstraint("list", ",".join(f'"{text}"' for text in textlist))

    def createCustomConstraint(self, formula: str) -> DataValidationConstraint:  # noqa: N803
        return DataValidationConstraint("custom", formula)

    def createValidation(
        self, constraint: DataValidationConstraint, regions: CellRangeAddressList
    ) -> DataValidation:  # noqa: N803
        return DataValidation(constraint, regions)


class DataFormat:
    """POI resolves a format string to an index; openpyxl keeps the string, so the string is the id."""

    def getFormat(self, pattern: str) -> str:  # noqa: N802
        return pattern


class Font:
    def __init__(self):
        self.fontName: str | None = None
        self.fontHeightInPoints: float | None = None
        self.bold = False
        self.italic = False
        self.color: int | None = None  # an IndexedColors index

    def setFontName(self, name: str) -> None:  # noqa: N802
        self.fontName = name

    def setFontHeightInPoints(self, points: float) -> None:  # noqa: N802
        self.fontHeightInPoints = points

    def setBold(self, bold: bool) -> None:  # noqa: N802
        self.bold = bold

    def setItalic(self, italic: bool) -> None:  # noqa: N802
        self.italic = italic

    def setColor(self, color: int) -> None:  # noqa: N802
        self.color = color


class CellStyle:
    def __init__(self, workbook: Workbook):
        self._wb = workbook
        self.font = Font()
        self.alignment: HorizontalAlignment | None = None
        self.verticalAlignment: VerticalAlignment | None = None
        self.wrapText: bool | None = None
        self.borders: dict[str, BorderStyle | None] = {
            "left": None,
            "right": None,
            "top": None,
            "bottom": None,
        }
        self.borderColors: dict[str, int] = {}
        self.fillPattern: FillPatternType | None = None
        self.fillForegroundColor: int | None = None
        self.dataFormat: str | None = None  # None: General

    def setFont(self, font: Font) -> None:  # noqa: N802
        self.font = font

    def setAlignment(self, alignment: HorizontalAlignment) -> None:  # noqa: N802
        self.alignment = alignment

    def setVerticalAlignment(self, alignment: VerticalAlignment) -> None:  # noqa: N802
        self.verticalAlignment = alignment

    def setWrapText(self, wrapped: bool) -> None:  # noqa: N802
        self.wrapText = wrapped

    def _border(self, side: str, style: BorderStyle | None = None, color: int | None = None) -> None:
        if style is not None:
            self.borders[side] = style
        if color is not None:
            self.borderColors[side] = color

    def setBorderLeft(self, style: BorderStyle) -> None:  # noqa: N802
        self._border("left", style=style)

    def setBorderRight(self, style: BorderStyle) -> None:  # noqa: N802
        self._border("right", style=style)

    def setBorderTop(self, style: BorderStyle) -> None:  # noqa: N802
        self._border("top", style=style)

    def setBorderBottom(self, style: BorderStyle) -> None:  # noqa: N802
        self._border("bottom", style=style)

    def setLeftBorderColor(self, color: int) -> None:  # noqa: N802
        self._border("left", color=color)

    def setRightBorderColor(self, color: int) -> None:  # noqa: N802
        self._border("right", color=color)

    def setTopBorderColor(self, color: int) -> None:  # noqa: N802
        self._border("top", color=color)

    def setBottomBorderColor(self, color: int) -> None:  # noqa: N802
        self._border("bottom", color=color)

    def setFillPattern(self, pattern: FillPatternType) -> None:  # noqa: N802
        self.fillPattern = pattern

    def setFillForegroundColor(self, color: int) -> None:  # noqa: N802
        self.fillForegroundColor = color

    def setDataFormat(self, fmt: str) -> None:  # noqa: N802
        self.dataFormat = fmt

    def cloneStyleFrom(self, source: CellStyle) -> None:  # noqa: N802
        self.font = Font()
        self.font.__dict__.update(source.font.__dict__)
        self.alignment, self.verticalAlignment, self.wrapText = (
            source.alignment,
            source.verticalAlignment,
            source.wrapText,
        )
        self.borders, self.borderColors = dict(source.borders), dict(source.borderColors)
        self.fillPattern, self.fillForegroundColor = source.fillPattern, source.fillForegroundColor
        self.dataFormat = source.dataFormat


class Cell:
    def __init__(self, row: Row, column: int):
        self.row, self.column = row, column
        self.style: CellStyle | None = None
        self.value: Any = None
        self.type = "n"  # blank and numeric cells; "s" once a string is set

    def getColumnIndex(self) -> int:  # noqa: N802
        return self.column

    def getRow(self) -> Row:  # noqa: N802
        return self.row

    def setCellValue(self, value: Any) -> None:  # noqa: N802
        if value is None:
            raise ValueError("POI refuses a null cell value")
        self.value, self.type = value, "s" if isinstance(value, str) else "n"

    def getCellStyle(self) -> CellStyle | None:  # noqa: N802
        return self.style

    def setCellStyle(self, style: CellStyle) -> None:  # noqa: N802
        self.style = style


class Row:
    def __init__(self, sheet: Sheet, rowNum: int):  # noqa: N803
        self.sheet, self.rowNum = sheet, rowNum
        self.cells: dict[int, Cell] = {}
        self.height: float | None = None  # in points

    def getRowNum(self) -> int:  # noqa: N802
        return self.rowNum

    def createCell(self, column: int) -> Cell:  # noqa: N802
        self.cells[column] = Cell(self, column)
        return self.cells[column]

    def getCell(self, column: int) -> Cell | None:  # noqa: N802
        return self.cells.get(column)

    def setHeight(self, twips: int) -> None:  # noqa: N802
        self.height = twips / 20

    def setHeightInPoints(self, points: float) -> None:  # noqa: N802
        self.height = points


class Sheet:
    def __init__(self, workbook: Workbook, index: int):
        self._wb, self.index = workbook, index
        self.rows: dict[int, Row] = {}
        self.columnWidths: dict[int, int] = {}
        self.defaultColumnStyles: dict[int, CellStyle] = {}
        self.mergedRegions: list[CellRangeAddress] = []
        self.validations: list[DataValidation] = []

    def createRow(self, rowNum: int) -> Row:  # noqa: N803
        self.rows[rowNum] = Row(self, rowNum)
        return self.rows[rowNum]

    def getRow(self, rowNum: int) -> Row | None:  # noqa: N803
        return self.rows.get(rowNum)

    def getLastRowNum(self) -> int:  # noqa: N802
        return max(self.rows) if self.rows else -1

    def setColumnWidth(self, column: int, width: int) -> None:  # noqa: N802
        self.columnWidths[column] = width

    def setDefaultColumnStyle(self, column: int, style: CellStyle) -> None:  # noqa: N802
        self.defaultColumnStyles[column] = style

    def addMergedRegion(self, region: CellRangeAddress) -> None:  # noqa: N802
        self.mergedRegions.append(region)

    def getDataValidationHelper(self) -> DataValidationHelper:  # noqa: N802
        return DataValidationHelper()

    def addValidationData(self, validation: DataValidation) -> None:  # noqa: N802
        self.validations.append(validation)

    @property
    def name(self) -> str:
        return self._wb.sheetNames[self.index]


class Workbook:
    def __init__(self):
        self.sheets: list[Sheet] = []
        self.sheetNames: list[str] = []

    def createSheet(self, name: str | None = None) -> Sheet:
        index = len(self.sheets)
        self.sheets.append(Sheet(self, index))
        self.sheetNames.append(name or f"Sheet{index + 1}")
        return self.sheets[-1]

    def setSheetName(self, index: int, name: str) -> None:  # noqa: N802
        self.sheetNames[index] = name

    def getSheetIndex(self, sheet: Sheet) -> int:  # noqa: N802
        return sheet.index

    def createCellStyle(self) -> CellStyle:  # noqa: N802
        return CellStyle(self)

    def createFont(self) -> Font:  # noqa: N802
        return Font()

    def createDataFormat(self) -> DataFormat:  # noqa: N802
        return DataFormat()

    def write(self, out: io.BytesIO) -> None:
        _save(self, out)


def _color(index: int | None) -> Color:
    return Color(indexed=index) if index is not None else Color()


def _apply(target, style: CellStyle | None) -> None:
    if style is None:
        return
    font = _Font(
        name=style.font.fontName or "Calibri",
        size=style.font.fontHeightInPoints,
        bold=style.font.bold,
        italic=style.font.italic,
        color=_color(style.font.color),
    )
    target.font = font
    target.fill = PatternFill(
        patternType=(style.fillPattern.value if style.fillPattern else "none"),
        fgColor=_color(style.fillForegroundColor),
    )
    target.border = Border(
        left=Side(style=_side(style, "left"), color=_color(style.borderColors.get("left"))),
        right=Side(style=_side(style, "right"), color=_color(style.borderColors.get("right"))),
        top=Side(style=_side(style, "top"), color=_color(style.borderColors.get("top"))),
        bottom=Side(style=_side(style, "bottom"), color=_color(style.borderColors.get("bottom"))),
    )
    target.alignment = Alignment(
        horizontal=style.alignment.value if style.alignment else None,
        vertical=style.verticalAlignment.value if style.verticalAlignment else None,
        wrap_text=style.wrapText,
    )
    target.number_format = style.dataFormat or "General"


def _side(style: CellStyle, name: str) -> str | None:
    border = style.borders[name]
    return border.value if border is not None else None


def _save(workbook: Workbook, out: io.BytesIO) -> None:
    book = _Workbook()
    book.remove(book.active)
    # the font POI's workbook starts with: openpyxl's own default has a theme color instead
    book._fonts = IndexedList([_Font(name="Calibri", size=11, color=Color(indexed=8))])
    for sheet in workbook.sheets:
        ws = book.create_sheet(title=sheet.name)
        for column, units in sorted(sheet.columnWidths.items()):
            dimension = ws.column_dimensions[get_column_letter(column + 1)]
            dimension.width = units / 256
            if column in sheet.defaultColumnStyles:
                _apply(dimension, sheet.defaultColumnStyles[column])
        for region in sheet.mergedRegions:
            ws.merge_cells(
                start_row=region.firstRow + 1,
                start_column=region.firstCol + 1,
                end_row=region.lastRow + 1,
                end_column=region.lastCol + 1,
            )
        for validation in sheet.validations:
            _validation(ws, validation)
        for rowNum, row in sorted(sheet.rows.items()):
            if row.height is not None:
                ws.row_dimensions[rowNum + 1].height = row.height
            for column, cell in sorted(row.cells.items()):
                target = ws.cell(row=rowNum + 1, column=column + 1)
                if cell.value is not None:
                    target.value = cell.value
                    if cell.type == "s" and isinstance(cell.value, str) and cell.value.startswith("="):
                        target.data_type = "s"  # openpyxl would write a formula
                _apply(target, cell.style)
    book.save(raw := io.BytesIO())
    out.write(_keep_carriage_returns(raw.getvalue()))


def _keep_carriage_returns(package: bytes) -> bytes:
    """POI writes a carriage return inside a cell's text as the character reference &#13;, so it is
    still there when the sheet is read.  openpyxl writes the character itself, which is a line end
    the XML reader normalizes away (``\\r\\n`` reads back as ``\\n``)."""
    with zipfile.ZipFile(io.BytesIO(package)) as source:
        parts = [(item, source.read(item.filename)) for item in source.infolist()]
    if not any(b"\r" in data for item, data in parts if item.filename.endswith(".xml")):
        return package
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item, data in parts:
            target.writestr(item, data.replace(b"\r", b"&#13;") if item.filename.endswith(".xml") else data)
    return out.getvalue()


def _validation(ws, validation: DataValidation) -> None:
    """A data validation as XSSFDataValidation writes it: blank allowed, the prompt shown when
    there is one, the error box shown, and ``showDropDown`` set by suppressDropDownArrow (the
    schema's flag means the arrow is hidden)."""
    from openpyxl.worksheet.datavalidation import DataValidation as _DataValidation

    rule = _DataValidation(
        type=validation.constraint.kind,
        formula1=validation.constraint.formula,
        allow_blank=True,
        showErrorMessage=validation.showErrorBox,
        showDropDown=validation.suppressDropDownArrow,
        showInputMessage=validation.showPromptBox,
        promptTitle=validation.promptTitle,
        prompt=validation.prompt,
    )
    rule.sqref = " ".join(
        f"{get_column_letter(region.firstCol + 1)}{region.firstRow + 1}:{get_column_letter(region.lastCol + 1)}{region.lastRow + 1}"
        for region in validation.regions.ranges
    )
    ws.add_data_validation(rule)
