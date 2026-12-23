"""com.fastbee.common.annotation.Excel (springboot/fastbee-common/src/main/java/com/fastbee/common/annotation/Excel.java):
what ExcelUtil writes a bean field as.

``tools/gen_domain.py`` records each field's annotation on the generated bean as ``__excel__``,
with the members the source sets; the rest take the defaults below, the annotation's own.
The names are Java's, so a reader can hold the port against the annotation.
"""

from __future__ import annotations

from dataclasses import dataclass

# ColumnType
NUMERIC, STRING, IMAGE, TEXT = "NUMERIC", "STRING", "IMAGE", "TEXT"
# Type
ALL, EXPORT, IMPORT = "ALL", "EXPORT", "IMPORT"
# BigDecimal rounding constants, by the name the annotation gives them
ROUNDING_MODES = {
    "BigDecimal.ROUND_UP": "ROUND_UP",
    "BigDecimal.ROUND_DOWN": "ROUND_DOWN",
    "BigDecimal.ROUND_CEILING": "ROUND_CEILING",
    "BigDecimal.ROUND_FLOOR": "ROUND_FLOOR",
    "BigDecimal.ROUND_HALF_UP": "ROUND_HALF_UP",
    "BigDecimal.ROUND_HALF_DOWN": "ROUND_HALF_DOWN",
    "BigDecimal.ROUND_HALF_EVEN": "ROUND_HALF_EVEN",
    "BigDecimal.ROUND_UNNECESSARY": "ROUND_UNNECESSARY",
}


@dataclass(frozen=True)
class Excel:
    attribute: str  # the Java field the annotation is on; not a member of the annotation
    sort: int = 2147483647
    name: str = ""
    dateFormat: str = ""
    dictType: str = ""
    readConverterExp: str = ""
    separator: str = ","
    scale: int = -1
    roundingMode: str = "BigDecimal.ROUND_HALF_EVEN"
    height: float = 14.0
    width: float = 16.0
    suffix: str = ""
    defaultValue: str = ""
    prompt: str = ""
    wrapText: bool = False
    combo: tuple[str, ...] = ()
    comboReadDict: bool = False
    needMerge: bool = False
    isExport: bool = True
    targetAttr: str = ""
    isStatistics: bool = False
    cellType: str = STRING
    headerBackgroundColor: str = "GREY_50_PERCENT"  # IndexedColors
    headerColor: str = "WHITE"
    backgroundColor: str = "WHITE"
    color: str = "BLACK"
    align: str = "CENTER"  # HorizontalAlignment
    handler: str = "com.fastbee.common.utils.poi.ExcelHandlerAdapter"
    args: tuple[str, ...] = ()
    type: str = ALL


__all__ = ["ALL", "EXPORT", "IMAGE", "IMPORT", "NUMERIC", "ROUNDING_MODES", "STRING", "TEXT", "Excel"]
