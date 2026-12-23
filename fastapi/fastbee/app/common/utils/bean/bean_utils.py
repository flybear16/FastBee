"""org.springframework.beans.BeanUtils.copyProperties(source, target), spring-beans 5.3.39:
every property the target can write and the source can read under the same name, where the
source's type fits the target's; a null value is copied too.  The ported beans keep their Java
field types, so the assignability is a comparison of the two declared types."""

from __future__ import annotations

from typing import Any


def copyProperties(source: Any, target: Any) -> None:  # noqa: N803
    if source is None or target is None:
        raise ValueError("Source must not be null" if source is None else "Target must not be null")
    readers = {field.name: field for field in type(source).all_fields() if not field.derived}
    for field in type(target).all_fields():
        if field.derived:
            continue
        reader = readers.get(field.name)
        if reader is None or not _assignable(field.java_type, reader.java_type):
            continue
        setattr(target, field.name, getattr(source, field.name))


def _assignable(target: str, source: str) -> bool:
    if target == source or target in ("Object", "java.lang.Object"):
        return True
    return frozenset((target, source)) in _BOXED_PAIRS


_BOXED_PAIRS = frozenset(
    frozenset((wrapper, primitive))
    for wrapper, primitive in (
        ("Integer", "int"),
        ("Long", "long"),
        ("Short", "short"),
        ("Byte", "byte"),
        ("Boolean", "boolean"),
        ("Double", "double"),
        ("Float", "float"),
        ("Character", "char"),
    )
)
