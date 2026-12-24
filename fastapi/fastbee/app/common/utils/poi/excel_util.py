"""com.fastbee.common.utils.poi.ExcelUtil (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/poi/ExcelUtil.java):
the export side.

A bean's ``__excel__`` (``fastbee.app.common.annotation.excel.Excel``) says which fields become
columns and how.  The list is written to a sheet the way ExcelUtil does it, through the
POI-like objects of ``poi.py``.  FastBee's beans use no sub-lists (``Collection`` fields),
handlers, dictionary columns or ``combo``; those branches are left out.  Reading a workbook
back (``importExcel``) is ported where the translate import needs it.
"""

from __future__ import annotations

import decimal
import io
import logging
import math
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    ROUND_UP,
    Decimal,
    localcontext,
)
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from fastbee.app.common.annotation.excel import ALL, EXPORT, IMPORT, NUMERIC, STRING, TEXT, Excel
from fastbee.app.common.utils import convert, date_utils, string_utils
from fastbee.app.common.utils.convert import to_bigDecimal, to_float, to_long  # noqa: N803
from fastbee.app.common.utils.poi import poi
from fastbee.web.convert import parse_date
from fastbee.web.errors import UtilException
from fastbee.web.jackson import AjaxResult
from fastbee.web.jdtoa import java_double
from fastbee.web.text import java_split

log = logging.getLogger("com.fastbee.common.utils.poi.ExcelUtil")

SEPARATOR = ","
FORMULA_REGEX_STR = r"=|-|\+|@"
FORMULA_STR = ("=", "-", "+", "@")
SHEET_SIZE = 65536
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DEFAULT_HANDLER = "com.fastbee.common.utils.poi.ExcelHandlerAdapter"
ROUNDING = {
    "BigDecimal.ROUND_UP": ROUND_UP,
    "BigDecimal.ROUND_DOWN": ROUND_DOWN,
    "BigDecimal.ROUND_CEILING": ROUND_CEILING,
    "BigDecimal.ROUND_FLOOR": ROUND_FLOOR,
    "BigDecimal.ROUND_HALF_UP": ROUND_HALF_UP,
    "BigDecimal.ROUND_HALF_DOWN": ROUND_HALF_DOWN,
    "BigDecimal.ROUND_HALF_EVEN": ROUND_HALF_EVEN,
}
DOUBLE_FORMAT = "######0.00"  # DecimalFormat, for the statistics row


def _index(color: str) -> int:
    return poi.IndexedColors[color].index


# Excel's error values as POI's getErrorCellValue() codes them
ERROR_CODES = {"#NULL!": 0, "#DIV/0!": 7, "#VALUE!": 15, "#REF!": 23, "#NAME?": 29, "#NUM!": 36, "#N/A": 42}
_DATE_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_DATE_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _excel_date(serial: float) -> datetime:
    """POI's DateUtil.getJavaDate: an Excel serial number as a wall time in the 1900 date system."""
    whole_days = math.floor(serial)
    millis_in_day = int((serial - whole_days) * 86400000 + 0.5)
    day_adjust = 0 if whole_days < 61 else -1  # the fictitious 1900-02-29
    return datetime(1900, 1, 1) + timedelta(days=whole_days + day_adjust, milliseconds=millis_in_day)


def _java_date_text(value: datetime) -> str:
    """java.util.Date.toString(): "Sat Dec 20 17:51:42 CST 2026"."""
    from fastbee.app.common.utils.date_utils import _Fields

    zone = "CDT" if _Fields(value).daylight else "CST"
    return "{} {} {:02d} {:02d}:{:02d}:{:02d} {} {}".format(
        _DATE_WEEKDAYS[value.weekday()],
        _DATE_MONTHS[value.month - 1],
        value.day,
        value.hour,
        value.minute,
        value.second,
        zone,
        value.year,
    )


class ExcelUtil:
    def __init__(self, clazz: type):
        self.clazz = clazz
        self.sysDictMap: dict[str, str] = {}
        self.sheetName: str | None = None
        self.type: str | None = None
        self.wb: poi.Workbook | None = None
        self.sheet: poi.Sheet | None = None
        self.styles: dict[str, poi.CellStyle] = {}
        self.list: list = []
        self.fields: list[Excel] = []
        self.rownum = 0
        self.title: str | None = None
        self.maxHeight = 0
        self.statistics: dict[int, float] = {}
        self.includeFields: tuple[str, ...] | None = None
        self.excludeFields: tuple[str, ...] | None = None

    def showColumn(self, *fields: str) -> None:  # noqa: N802
        self.includeFields = fields

    def hideColumn(self, *fields: str) -> None:  # noqa: N802
        self.excludeFields = fields

    # ------------------------------------------------------------------ set-up

    def init(self, list, sheetName: str, title: str, type: str) -> None:  # noqa: A002, N803
        self.list = list if list is not None else []
        self.sheetName, self.type, self.title = sheetName, type, title
        self.createExcelField()
        self.createWorkbook()
        self.createTitle()

    def createExcelField(self) -> None:  # noqa: N802
        self.fields = sorted(self.getFields(), key=lambda attr: attr.sort)
        self.maxHeight = self.getRowHeight()

    def getFields(self) -> list[Excel]:  # noqa: N802
        """The superclass's annotated fields, then the class's own, that match the type and the
        shown or hidden columns."""
        base = self.clazz.__base__
        annotated = [
            *(base.__dict__.get("__excel__", ()) if base is not None else ()),
            *self.clazz.__dict__.get("__excel__", ()),
        ]
        if self.includeFields:
            annotated = [attr for attr in annotated if attr.attribute in self.includeFields]
        elif self.excludeFields:
            annotated = [attr for attr in annotated if attr.attribute not in self.excludeFields]
        return [attr for attr in annotated if attr.type in (ALL, self.type)]

    def getRowHeight(self) -> int:  # noqa: N802
        return int(max((attr.height for attr in self.fields), default=0) * 20)  # the (short) cast, in twips

    def createWorkbook(self) -> None:  # noqa: N802
        self.wb = poi.Workbook()
        self.sheet = self.wb.createSheet()
        self.wb.setSheetName(0, self.sheetName)
        self.styles = self.createStyles(self.wb)

    @staticmethod
    def _header_key(attr: Excel) -> str:
        return f"header_{attr.headerColor}_{attr.headerBackgroundColor}"

    @staticmethod
    def _data_key(attr: Excel) -> str:
        return f"data_{attr.align}_{attr.color}_{attr.backgroundColor}_{attr.cellType}_{str(attr.wrapText).lower()}"

    def createStyles(self, wb: poi.Workbook) -> dict[str, poi.CellStyle]:  # noqa: N802
        grey = _index("GREY_50_PERCENT")

        def grid(style: poi.CellStyle) -> poi.CellStyle:
            for side in ("Right", "Left", "Top", "Bottom"):
                getattr(style, f"setBorder{side}")(poi.BorderStyle.THIN)
                getattr(style, f"set{side}BorderColor")(grey)
            return style

        def centered(style: poi.CellStyle) -> poi.CellStyle:
            style.setAlignment(poi.HorizontalAlignment.CENTER)
            style.setVerticalAlignment(poi.VerticalAlignment.CENTER)
            return style

        def arial(size: int, bold: bool = False, color: int | None = None) -> poi.Font:
            font = wb.createFont()
            font.setFontName("Arial")
            font.setFontHeightInPoints(size)
            font.setBold(bold)
            if color is not None:
                font.setColor(color)
            return font

        style = centered(wb.createCellStyle())
        style.setFont(arial(16, bold=True))
        style.setDataFormat(wb.createDataFormat().getFormat("@"))
        styles: dict[str, poi.CellStyle] = {"title": style}

        style = grid(centered(wb.createCellStyle()))
        style.setFont(arial(10))
        styles["data"] = style

        style = centered(wb.createCellStyle())
        style.setFont(arial(10))
        styles["total"] = style

        styles.update(self.annotationHeaderStyles(wb, styles))
        styles.update(self.annotationDataStyles(wb))
        return styles

    def annotationHeaderStyles(
        self, wb: poi.Workbook, styles: dict[str, poi.CellStyle]
    ) -> dict[str, poi.CellStyle]:  # noqa: N802
        headerStyles: dict[str, poi.CellStyle] = {}
        for attr in self.fields:
            key = self._header_key(attr)
            if key not in headerStyles:
                style = wb.createCellStyle()
                style.cloneStyleFrom(styles["data"])
                style.setAlignment(poi.HorizontalAlignment.CENTER)
                style.setVerticalAlignment(poi.VerticalAlignment.CENTER)
                style.setFillForegroundColor(_index(attr.headerBackgroundColor))
                style.setFillPattern(poi.FillPatternType.SOLID_FOREGROUND)
                style.setFont(self._font(wb, 10, True, _index(attr.headerColor)))
                style.setDataFormat(wb.createDataFormat().getFormat("@"))
                headerStyles[key] = style
        return headerStyles

    @staticmethod
    def _font(wb: poi.Workbook, size: int, bold: bool, color: int | None = None) -> poi.Font:
        font = wb.createFont()
        font.setFontName("Arial")
        font.setFontHeightInPoints(size)
        font.setBold(bold)
        if color is not None:
            font.setColor(color)
        return font

    def annotationDataStyles(self, wb: poi.Workbook) -> dict[str, poi.CellStyle]:  # noqa: N802
        styles: dict[str, poi.CellStyle] = {}
        for attr in self.fields:
            self.annotationDataStylesFor(wb, styles, attr)
        return styles

    def annotationDataStylesFor(
        self, wb: poi.Workbook, styles: dict[str, poi.CellStyle], attr: Excel
    ) -> None:  # noqa: N802
        key = self._data_key(attr)
        if key in styles:
            return
        grey = _index("GREY_50_PERCENT")
        style = wb.createCellStyle()
        style.setAlignment(poi.HorizontalAlignment[attr.align])
        style.setVerticalAlignment(poi.VerticalAlignment.CENTER)
        for side in ("Right", "Left", "Top", "Bottom"):
            getattr(style, f"setBorder{side}")(poi.BorderStyle.THIN)
            getattr(style, f"set{side}BorderColor")(grey)
        style.setFillPattern(poi.FillPatternType.SOLID_FOREGROUND)
        style.setFillForegroundColor(_index(attr.backgroundColor))
        style.setWrapText(attr.wrapText)
        style.setFont(self._font(wb, 10, False, _index(attr.color)))
        if attr.cellType == TEXT:
            style.setDataFormat(wb.createDataFormat().getFormat("@"))
        styles[key] = style

    def createTitle(self) -> None:  # noqa: N802
        if string_utils.isNotEmpty(self.title):
            titleLastCol = len(self.fields) - 1
            if self.rownum == 0:
                titleRow = self.sheet.createRow(self.rownum)
                self.rownum += 1
            else:
                titleRow = self.sheet.createRow(0)
            titleRow.setHeightInPoints(30)
            titleCell = titleRow.createCell(0)
            titleCell.setCellStyle(self.styles["title"])
            titleCell.setCellValue(self.title)
            self.sheet.addMergedRegion(
                poi.CellRangeAddress(titleRow.getRowNum(), titleRow.getRowNum(), 0, titleLastCol)
            )

    # ------------------------------------------------------------------ export

    def exportExcel(self, first, *rest) -> Any:  # noqa: N802
        """``exportExcel(response, list, sheetName[, title])`` writes to the response;
        ``exportExcel(list, sheetName[, title])`` writes a file under the download path and
        answers its name; ``exportExcel(response)`` and ``exportExcel()`` write out what
        ``init`` built."""
        if hasattr(first, "getOutputStream"):
            if rest:
                first.setContentType(XLSX_CONTENT_TYPE)
                first.setCharacterEncoding("utf-8")
                self.init(rest[0], rest[1], rest[2] if len(rest) > 2 else "", EXPORT)
            self.exportExcelToResponse(first)
            return None
        if rest:
            self.init(first, rest[0], rest[1] if len(rest) > 1 else "", EXPORT)
        return self.exportExcelToFile()

    def importTemplateExcel(self, response, sheetName: str, title: str = "") -> None:  # noqa: N802
        """``importTemplateExcel(response, sheetName[, title])``: the header row of the columns an
        import reads, with nothing below it, written to the response."""
        response.setContentType(XLSX_CONTENT_TYPE)
        response.setCharacterEncoding("utf-8")
        self.init(None, sheetName, title, IMPORT)
        self.exportExcelToResponse(response)

    def exportExcelToResponse(self, response) -> None:  # noqa: N802
        try:
            self.writeSheet()
            out = io.BytesIO()
            self.wb.write(out)
            response.getOutputStream().write(out.getvalue())
        except Exception as e:  # Java logs it and leaves the response as it is
            log.error("导出Excel异常%s", e)

    def exportExcelToFile(self):  # noqa: N802
        try:
            self.writeSheet()
            filename = self.encodingFilename(self.sheetName)
            out = io.BytesIO()
            self.wb.write(out)
            Path(self.getAbsoluteFile(filename)).write_bytes(out.getvalue())
            return AjaxResult.success(filename)
        except Exception as e:
            log.error("导出Excel异常%s", e)
            raise UtilException("导出Excel失败，请联系网站管理员！")

    def writeSheet(self) -> None:  # noqa: N802
        sheetNo = max(1, math.ceil(len(self.list) * 1.0 / SHEET_SIZE))
        for index in range(sheetNo):
            self.createSheet(sheetNo, index)
            row = self.sheet.createRow(self.rownum)
            column = 0
            for attr in self.fields:
                self.createHeadCell(attr, row, column)
                column += 1
            if self.type == EXPORT:
                self.fillExcelData(index, row)
                self.addStatisticsRow()

    def createSheet(self, sheetNo: int, index: int) -> None:  # noqa: N802
        if sheetNo > 1 and index > 0:
            self.sheet = self.wb.createSheet()
            self.createTitle()
            self.wb.setSheetName(index, self.sheetName + str(index))

    def fillExcelData(self, index: int, row: poi.Row) -> None:  # noqa: N802
        startNo = index * SHEET_SIZE
        endNo = min(startNo + SHEET_SIZE, len(self.list))
        currentRowNum = self.rownum + 1  # after the head row
        for i in range(startNo, endNo):
            row = self.sheet.createRow(currentRowNum)
            vo = self.list[i]
            column = 0
            for attr in self.fields:
                self.addCell(attr, row, vo, column)
                column += 1
            currentRowNum += 1

    def createHeadCell(self, attr: Excel, row: poi.Row, column: int) -> poi.Cell:  # noqa: N802
        cell = row.createCell(column)
        cell.setCellValue(attr.name)
        self.setDataValidation(attr, row, column)
        cell.setCellStyle(self.styles[self._header_key(attr)])
        return cell

    def setDataValidation(self, attr: Excel, row: poi.Row, column: int) -> None:  # noqa: N802
        """The column width, and a prompt box or drop-down list on the first hundred data rows
        when the column declares one."""
        if "注：" in attr.name:
            self.sheet.setColumnWidth(column, 6000)
        else:
            self.sheet.setColumnWidth(column, int((attr.width + 0.72) * 256))
        if attr.prompt or attr.combo or attr.comboReadDict:
            comboArray = list(attr.combo)
            if attr.comboReadDict:
                from fastbee.app.common.utils.dict_utils import DictUtils

                if f"combo_{attr.dictType}" not in self.sysDictMap:
                    self.sysDictMap[f"combo_{attr.dictType}"] = DictUtils.getDictLabels(attr.dictType)
                comboArray = string_utils.split(
                    self.sysDictMap[f"combo_{attr.dictType}"], DictUtils.SEPARATOR
                )
            if len(comboArray) > 15 or len("".join(comboArray)) > 255:
                # more than 15 values, or 255 characters: a list constraint cannot hold them, a
                # hidden sheet does
                self.setXSSFValidationWithHidden(self.sheet, comboArray, attr.prompt, 1, 100, column, column)
            else:
                self.setPromptOrValidation(self.sheet, comboArray, attr.prompt, 1, 100, column, column)

    def setPromptOrValidation(
        self,
        sheet: poi.Sheet,
        textlist: list[str],
        promptContent: str,
        firstRow: int,
        endRow: int,
        firstCol: int,
        endCol: int,
    ) -> None:  # noqa: N802
        helper = sheet.getDataValidationHelper()
        constraint = (
            helper.createExplicitListConstraint(textlist)
            if textlist
            else helper.createCustomConstraint("DD1")
        )
        regions = poi.CellRangeAddressList()
        regions.addCellRangeAddress(firstRow, endRow, firstCol, endCol)
        dataValidation = helper.createValidation(constraint, regions)
        if string_utils.isNotEmpty(promptContent):
            dataValidation.createPromptBox("", promptContent)
            dataValidation.setShowPromptBox(True)
        dataValidation.setSuppressDropDownArrow(True)
        dataValidation.setShowErrorBox(True)
        sheet.addValidationData(dataValidation)

    def setXSSFValidationWithHidden(
        self,
        sheet: poi.Sheet,
        textlist: list[str],
        promptContent: str,
        firstRow: int,
        endRow: int,
        firstCol: int,
        endCol: int,
    ) -> None:  # noqa: N802
        raise NotImplementedError("a drop-down of more than 15 values: no FastBee column declares one")

    def addCell(self, attr: Excel, row: poi.Row, vo: Any, column: int) -> poi.Cell | None:  # noqa: N802
        cell = None
        try:
            row.setHeight(self.maxHeight)
            if attr.isExport:  # a column meant to be filled in by the user stays empty
                cell = row.createCell(column)
                style = self.styles[self._data_key(attr)]
                cell.setCellStyle(style)
                value = self.getTargetValue(vo, attr)
                if attr.dateFormat and value is not None:
                    # the style is shared by every cell of the column: its format changes for all
                    style.setDataFormat(self.wb.createDataFormat().getFormat(attr.dateFormat))
                    cell.setCellValue(self.parseDateToStr(attr.dateFormat, value))
                elif attr.readConverterExp and value is not None:
                    cell.setCellValue(
                        self.convertByExp(convert.to_str(value), attr.readConverterExp, attr.separator)
                    )
                elif attr.dictType and value is not None:
                    if attr.dictType + str(value) not in self.sysDictMap:
                        self.sysDictMap[attr.dictType + str(value)] = self.convertDictByExp(
                            convert.to_str(value), attr.dictType, attr.separator
                        )
                    cell.setCellValue(self.sysDictMap[attr.dictType + str(value)])
                elif isinstance(value, Decimal) and attr.scale != -1:
                    cell.setCellValue(self._scaled(value, attr))
                elif attr.handler != DEFAULT_HANDLER:
                    cell.setCellValue(self.dataFormatHandlerAdapter(value, attr, cell))
                else:
                    self.setCellVo(value, attr, cell)
                self.addStatisticsData(column, self._java_text(value), attr)
        except Exception as e:  # Java logs it and goes on with the next column
            log.error("导出Excel失败%s", e)
        return cell

    @staticmethod
    def _scaled(value: Decimal, attr: Excel) -> float:
        """BigDecimal.setScale(scale, roundingMode).doubleValue(); ROUND_UNNECESSARY raises when
        digits would be lost."""
        exponent = Decimal(1).scaleb(-attr.scale)
        if attr.roundingMode == "BigDecimal.ROUND_UNNECESSARY":
            with localcontext() as context:
                context.traps[decimal.Inexact] = True
                return float(value.quantize(exponent, rounding=ROUND_HALF_EVEN))
        return float(value.quantize(exponent, rounding=ROUNDING[attr.roundingMode]))

    def setCellVo(self, value: Any, attr: Excel, cell: poi.Cell) -> None:  # noqa: N802
        if attr.cellType in (STRING, TEXT):
            # Convert.toStr(Object): a Date answers its own toString, e.g. Fri May 31 14:25:30 CST 2024
            cellValue = self._java_text(value)
            if cellValue is not None and string_utils.startsWithAny(cellValue, *FORMULA_STR):
                # a cell that starts with =, -, + or @ would be a formula: a tab goes in front
                cellValue = re.sub(FORMULA_REGEX_STR, lambda match: "\t" + match.group(0), cellValue, count=1)
            if isinstance(value, (list, tuple)) and cellValue == "[]":
                cellValue = ""
            cell.setCellValue(attr.defaultValue if cellValue is None else cellValue + attr.suffix)
        elif attr.cellType == NUMERIC:
            if value is not None:
                cell.setCellValue(
                    convert.to_double(value) if "." in convert.to_str(value) else convert.to_int(value)
                )

    def dataFormatHandlerAdapter(self, value: Any, attr: Excel, cell: poi.Cell) -> str | None:  # noqa: N802
        raise NotImplementedError(f"an Excel handler ({attr.handler}): no FastBee column declares one")

    @staticmethod
    def convertByExp(propertyValue: str | None, converterExp: str, separator: str) -> str:  # noqa: N802
        """``0=男,1=女``: the label of the value; several values joined by the separator become
        the labels in the order of the expression."""
        propertyString: list[str] = []
        for item in java_split(converterExp, separator):
            itemArray = java_split(item, "=")
            if propertyValue is not None and separator in propertyValue:
                for value in java_split(propertyValue, separator):
                    if itemArray[0] == value:
                        propertyString.append(itemArray[1] + separator)
                        break
            elif itemArray[0] == propertyValue:
                return itemArray[1]
        return string_utils.stripEnd("".join(propertyString), separator)

    @staticmethod
    def reverseByExp(propertyValue: str | None, converterExp: str, separator: str) -> str:  # noqa: N802
        propertyString: list[str] = []
        for item in java_split(converterExp, separator):
            itemArray = java_split(item, "=")
            if propertyValue is not None and separator in propertyValue:
                for value in java_split(propertyValue, separator):
                    if itemArray[1] == value:
                        propertyString.append(itemArray[0] + separator)
                        break
            elif itemArray[1] == propertyValue:
                return itemArray[0]
        return string_utils.stripEnd("".join(propertyString), separator)

    @staticmethod
    def convertDictByExp(dictValue: str | None, dictType: str, separator: str) -> str | None:  # noqa: N802
        from fastbee.app.common.utils.dict_utils import DictUtils

        return DictUtils.getDictLabel(dictType, dictValue, separator)

    @staticmethod
    def reverseDictByExp(dictLabel: str | None, dictType: str, separator: str) -> str | None:  # noqa: N802
        from fastbee.app.common.utils.dict_utils import DictUtils

        return DictUtils.getDictValue(dictType, dictLabel, separator)

    def addStatisticsData(self, index: int, text: str | None, entity: Excel) -> None:  # noqa: N802
        if entity is not None and entity.isStatistics:
            temp = 0.0
            if index not in self.statistics:
                self.statistics[index] = temp
            try:
                temp = float(text)
            except (TypeError, ValueError):
                pass
            self.statistics[index] = self.statistics[index] + temp

    def addStatisticsRow(self) -> None:  # noqa: N802
        if self.statistics:
            row = self.sheet.createRow(self.sheet.getLastRowNum() + 1)
            cell = row.createCell(0)
            cell.setCellStyle(self.styles["total"])
            cell.setCellValue("合计")
            for key in self.statistics:  # a HashMap's iteration order is not kept
                cell = row.createCell(key)
                cell.setCellStyle(self.styles["total"])
                cell.setCellValue(self._decimal_format(DOUBLE_FORMAT, self.statistics[key]))
            self.statistics.clear()

    @staticmethod
    def _decimal_format(pattern: str, value: float) -> str:
        fraction = pattern.split(".")[1].count("0") if "." in pattern else 0
        return f"{value:.{fraction}f}"

    def encodingFilename(self, filename: str) -> str:  # noqa: N802
        return str(uuid.uuid4()) + "_" + filename + ".xlsx"

    def getAbsoluteFile(self, filename: str) -> str:  # noqa: N802
        from fastbee.app.common.config.ruo_yi_config import RuoYiConfig

        downloadPath = RuoYiConfig.getDownloadPath() + filename
        Path(downloadPath).parent.mkdir(parents=True, exist_ok=True)
        return downloadPath

    # ------------------------------------------------------------------ import

    def importExcel(self, stream, *rest) -> list:  # noqa: N802
        """``importExcel(is)`` or ``importExcel(is, titleNum)``: the first sheet's rows, each as a
        bean, under the columns the header names; a failure comes out as UtilException."""
        titleNum = rest[0] if rest else 0
        try:
            return self._import_sheet("", stream, titleNum)
        except Exception as e:  # Java logs it and answers the message
            log.error("导入Excel异常%s", e)
            raise UtilException(str(e) or None)

    def importExcelFrom(self, sheetName: str, stream, titleNum: int) -> list:  # noqa: N802
        """``importExcel(sheetName, is, titleNum)``: throws what goes wrong."""
        return self._import_sheet(sheetName, stream, titleNum)

    OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # FileMagic.OLE2, an .xls workbook
    ZIP_MAGIC = b"PK\x03\x04"  # FileMagic.OOXML, an .xlsx package

    def _create_workbook(self, stream):
        """WorkbookFactory.create(is): the first eight bytes say which reader opens the stream."""
        head = stream.read(8)
        stream.seek(0)
        if head[:4] != self.ZIP_MAGIC:
            if head == self.OLE2_MAGIC:
                raise UtilException(
                    "暂不支持导入 .xls 工作簿"
                )  # the port reads xlsx only; the oracle opens it
            raise IOError("Your InputStream was neither an OLE2 stream, nor an OOXML stream")
        return load_workbook(io.BytesIO(stream.read()), data_only=True)

    def _import_sheet(self, sheetName: str, stream, titleNum: int) -> list:
        self.type = IMPORT
        self.wb = self._create_workbook(stream)
        sheet = self.wb[sheetName] if string_utils.isNotEmpty(sheetName) else self.wb.worksheets[0]
        if sheet is None:
            raise IOError("文件sheet不存在")
        beans: list = []
        rows = sheet.max_row - 1  # sheet.getLastRowNum()
        if rows <= 0:
            return beans
        header = sheet[titleNum + 1]
        present = [cell for cell in header if cell.value is not None]
        cellMap: dict[str | None, int] = {}
        for i in range(len(present)):
            cell = header[i] if i < len(header) else None
            value = (
                self._java_text(self.getCellValue(header, i))
                if cell is not None and cell.value is not None
                else None
            )
            cellMap[value] = i
        fieldsMap: dict[int, Excel] = {}
        for attr in self.getFields():
            column = cellMap.get(attr.name)
            if column is not None:
                fieldsMap[column] = attr
        for i in range(titleNum + 1, rows + 1):
            row = sheet[i + 1]
            if self._rowEmpty(row):  # 从第2行开始取数据,默认第一行是表头
                continue
            entity = None
            for column, attr in fieldsMap.items():
                val = self.getCellValue(row, column)
                if entity is None:
                    entity = self.clazz()
                java_type = self._field_type(attr)
                text = convert.to_str(val)
                if java_type == "String":
                    if text is not None and string_utils.endsWith(text, ".0"):
                        val = string_utils.substringBefore(text, ".0")
                    elif attr.dateFormat:
                        val = self.parseDateToStr(attr.dateFormat, val)
                    else:
                        val = text
                elif java_type in ("Integer", "int") and string_utils.isNumeric(text):
                    val = convert.to_int(val)
                elif java_type in ("Long", "long") and string_utils.isNumeric(text):
                    val = to_long(val)
                elif java_type in ("Double", "double"):
                    val = convert.to_double(val)
                elif java_type in ("Float", "float"):
                    val = to_float(val)
                elif java_type == "BigDecimal":
                    val = to_bigDecimal(val)
                elif java_type == "Date":
                    if isinstance(val, str):
                        val = parse_date(val)
                    elif isinstance(val, float):
                        val = _excel_date(val)
                elif java_type in ("Boolean", "boolean"):
                    val = convert.to_bool(val) or False
                if attr.readConverterExp:
                    val = self.reverseByExp(convert.to_str(val), attr.readConverterExp, attr.separator)
                elif attr.dictType:
                    if attr.dictType + str(val) not in self.sysDictMap:
                        self.sysDictMap[attr.dictType + str(val)] = self.reverseDictByExp(
                            convert.to_str(val), attr.dictType, attr.separator
                        )
                    val = self.sysDictMap[attr.dictType + str(val)]
                setattr(entity, attr.attribute, self._setterValue(java_type, val))
            beans.append(entity)
        return beans

    @staticmethod
    def _setterValue(java_type: str | None, val):  # noqa: N802
        """ReflectUtils.invokeMethodByName: a value of another class than the setter's parameter
        is converted with Hutool's Convert first, so an Integer setter takes Convert.toInt("") as
        null (a cell the readConverterExp could not translate)."""
        if val is None or java_type is None:
            return val
        if java_type == "String":
            if isinstance(val, str):
                return val
            text = convert.to_str(val)
            return string_utils.substringBefore(text, ".0") if string_utils.endsWith(text, ".0") else text
        whole = isinstance(val, int) and not isinstance(val, bool)
        if java_type == "Integer":
            return val if whole else convert.to_int(val)
        if java_type == "Long":
            return val if whole else to_long(val)
        if java_type == "Double":
            return val if isinstance(val, float) else convert.to_double(val)
        if java_type == "Float":
            return val if isinstance(val, float) else to_float(val)
        if java_type == "Date":
            return (
                parse_date(val)
                if isinstance(val, str)
                else val
                if isinstance(val, datetime)
                else _excel_date(val)
            )
        if java_type in ("Boolean", "boolean"):
            return val if isinstance(val, bool) else convert.to_bool(val)
        return val

    def _field_type(self, attr: Excel) -> str | None:
        """The Java type the bean's field declares, from the generated field table."""
        from fastbee.web.jackson import Field

        for cls in self.clazz.__mro__:
            for field in cls.__dict__.get("__fields__", ()):
                if isinstance(field, Field) and field.name == attr.attribute:
                    return field.java_type
        return None

    @staticmethod
    def _java_text(value: Any) -> str | None:
        """Object.toString(): a BigDecimal its plain text, a Date its own, a boolean its word."""
        if isinstance(value, datetime):
            return _java_date_text(value)
        return convert.to_str(value)

    @staticmethod
    def getCellValue(row, column: int) -> Any:  # noqa: N802
        """POI's cell value: a number is a String of its whole part, a BigDecimal of its fraction,
        a Date when the cell is date-formatted; text, boolean and error code as themselves."""
        if row is None:
            return None
        val: Any = ""
        try:
            cell = row[column] if column < len(row) else None
            if cell is None or cell.value is None:
                return val
            if cell.is_date:
                val = cell.value  # DateUtil.getJavaDate(serial)
            elif cell.data_type in ("n", "f", "d"):
                number = cell.value
                number = float(number)
                if number % 1 != 0:
                    val = Decimal(java_double(number))
                else:
                    val = ExcelUtil._decimal_format("0", number)
            elif cell.data_type == "s":
                val = cell.value
            elif cell.data_type == "b":
                val = bool(cell.value)
            elif cell.data_type == "e":
                val = ERROR_CODES.get(str(cell.value), 0)
        except Exception:
            return val
        return val

    @staticmethod
    def _rowEmpty(row) -> bool:  # noqa: N802
        """isRowEmpty: no cell, or every cell blank."""
        return row is None or all(cell.value is None for cell in row)

    # ------------------------------------------------------------------ values

    def getTargetValue(self, vo: Any, attr: Excel) -> Any:  # noqa: N802
        """The field's value, read as reflection reads it (not through a getter); with
        ``targetAttr`` the named field of that value, by dots when it has several parts."""
        o = getattr(vo, attr.attribute)
        target = attr.targetAttr
        if string_utils.isNotEmpty(target):
            for name in java_split(target, ".") if "." in target else [target]:
                o = self._value(o, name)
        return o

    @staticmethod
    def _value(o: Any, name: str) -> Any:
        if o is not None and name:
            o = getattr(o, name)
        return o

    @staticmethod
    def parseDateToStr(dateFormat: str, val: Any) -> str:  # noqa: N802
        if val is None:
            return ""
        return date_utils.parseDateToStr(dateFormat, val) if isinstance(val, (date, datetime)) else str(val)
