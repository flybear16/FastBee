"""com.fastbee.common.enums.TranslateType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/TranslateType.java).

What a translation import or export is about: the table the translations live in, and for an
export of the source texts the table, id column and name column they come from.
"""

from __future__ import annotations

from fastbee.app.common.constant.constants import (
    DICT_DATA,
    DICT_TYPE,
    MENU,
    THINGS_MODEL,
    THINGS_MODEL_TEMPLATE,
)
from fastbee.web.jackson import JavaEnum


class TranslateType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.TranslateType"
    __constants__ = (
        "MENU_TYPE",
        "DICT_DATA_TYPE",
        "DICT_TYPE_TYPE",
        "THINGS_MODEL_TYPE",
        "THINGS_MODEL_TEMPLATE_TYPE",
    )

    def __new__(
        cls, constant: str, value: str, translateTable: str, sourceTable: str, idColumn: str, nameColumn: str
    ):  # noqa: N803
        self = super().__new__(cls, constant)
        self.value, self.translateTable, self.sourceTable = value, translateTable, sourceTable
        self.idColumn, self.nameColumn = idColumn, nameColumn
        return self


TranslateType.MENU_TYPE = TranslateType(
    "MENU_TYPE", MENU, "sys_menu_translate", "sys_menu", "menu_id", "menu_name"
)
TranslateType.DICT_DATA_TYPE = TranslateType(
    "DICT_DATA_TYPE", DICT_DATA, "sys_dict_data_translate", "sys_dict_data", "dict_code", "dict_label"
)
TranslateType.DICT_TYPE_TYPE = TranslateType(
    "DICT_TYPE_TYPE", DICT_TYPE, "sys_dict_type_translate", "sys_dict_type", "dict_id", "dict_name"
)
TranslateType.THINGS_MODEL_TYPE = TranslateType(
    "THINGS_MODEL_TYPE",
    THINGS_MODEL,
    "iot_things_model_translate",
    "iot_things_model",
    "model_id",
    "model_name",
)
TranslateType.THINGS_MODEL_TEMPLATE_TYPE = TranslateType(
    "THINGS_MODEL_TEMPLATE_TYPE",
    THINGS_MODEL_TEMPLATE,
    "iot_things_model_template_translate",
    "iot_things_model_template",
    "template_id",
    "template_name",
)
