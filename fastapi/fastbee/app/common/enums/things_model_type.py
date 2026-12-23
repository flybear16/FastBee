"""com.fastbee.common.enums.ThingsModelType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/ThingsModelType.java):
the kind of a thing model, by its code, its type word and the name of the list it is grouped under."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

# (code, type, name, list) of each constant, in declaration order
_MEMBERS = {
    "PROP": (1, "PROPERTY", "属性", "properties"),
    "SERVICE": (2, "FUNCTION", "服务", "functions"),
    "EVENT": (3, "EVENT", "事件", "events"),
}


class ThingsModelType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.ThingsModelType"
    __constants__ = ("PROP", "SERVICE", "EVENT")

    PROP = "PROP"
    SERVICE = "SERVICE"
    EVENT = "EVENT"

    @property
    def code(self) -> int:
        return _MEMBERS[str(self)][0]

    @property
    def type(self) -> str:  # noqa: A003
        return _MEMBERS[str(self)][1]

    @property
    def name(self) -> str:
        return _MEMBERS[str(self)][2]

    @property
    def list(self) -> str:  # noqa: A003
        return _MEMBERS[str(self)][3]


ThingsModelType.PROP = ThingsModelType("PROP")
ThingsModelType.SERVICE = ThingsModelType("SERVICE")
ThingsModelType.EVENT = ThingsModelType("EVENT")


def getType(value):  # noqa: N802
    """ThingsModelType.getType: by an int code or by the type word; PROP where nothing matches.
    getType(int) unboxes, so a null is a NullPointerException; getType(String) answers PROP for
    null (equals on the constant)."""
    from fastbee.web.errors import NullPointerException

    if isinstance(value, str):
        for member in _MEMBERS.values():
            if member[1] == value:
                return ThingsModelType(_name(member))
        return ThingsModelType.PROP
    if value is None:  # getType(int): the null Integer unboxed
        raise NullPointerException(None)
    for member in _MEMBERS.values():
        if member[0] == value:
            return ThingsModelType(_name(member))
    return ThingsModelType.PROP


def getName(code: int) -> str:  # noqa: N802
    """ThingsModelType.getName(code): the list name of the type with that code, PROP's where none has."""
    for member in _MEMBERS.values():
        if member[0] == code:
            return member[3]
    return _MEMBERS["PROP"][3]


def _name(member: tuple) -> str:
    return next(key for key, value in _MEMBERS.items() if value is member)
