"""com.fastbee.common.enums.DataEnum (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/DataEnum.java):
the type word of a thing model's data definition and what it is called."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

# (type, msg) of each constant, in declaration order
_MEMBERS = {
    "DECIMAL": ("decimal", "十进制"),
    "DOUBLE": ("double", "双精度"),
    "ENUM": ("enum", "枚举"),
    "BOOLEAN": ("boolean", "布尔类型"),
    "INTEGER": ("integer", "整形"),
    "OBJECT": ("object", "对象"),
    "STRING": ("string", "字符串"),
    "ARRAY": ("array", "数组"),
}


class DataEnum(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.DataEnum"
    __constants__ = ("DECIMAL", "DOUBLE", "ENUM", "BOOLEAN", "INTEGER", "OBJECT", "STRING", "ARRAY")

    DECIMAL = "DECIMAL"
    DOUBLE = "DOUBLE"
    ENUM = "ENUM"
    BOOLEAN = "BOOLEAN"
    INTEGER = "INTEGER"
    OBJECT = "OBJECT"
    STRING = "STRING"
    ARRAY = "ARRAY"

    @property
    def type(self) -> str:  # noqa: A003
        return _MEMBERS[str(self)][0]

    @property
    def msg(self) -> str:
        return _MEMBERS[str(self)][1]


DataEnum.DECIMAL = DataEnum("DECIMAL")
DataEnum.DOUBLE = DataEnum("DOUBLE")
DataEnum.ENUM = DataEnum("ENUM")
DataEnum.BOOLEAN = DataEnum("BOOLEAN")
DataEnum.INTEGER = DataEnum("INTEGER")
DataEnum.OBJECT = DataEnum("OBJECT")
DataEnum.STRING = DataEnum("STRING")
DataEnum.ARRAY = DataEnum("ARRAY")


def convert(type_: str | None) -> DataEnum:
    """DataEnum.convert(type): the constant with that type word, STRING where nothing matches."""
    for name, (word, _) in _MEMBERS.items():
        if word == type_:
            return DataEnum(name)
    return DataEnum.STRING
