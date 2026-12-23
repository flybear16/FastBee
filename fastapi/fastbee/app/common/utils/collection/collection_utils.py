"""com.fastbee.common.utils.collection.CollectionUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/collection/CollectionUtils.java):
so far the in-memory page of a list, as the device's variable overview uses it."""

from __future__ import annotations

from fastbee.web.errors import JavaError, NullPointerException

OUT_OF_BOUNDS = "java.lang.IndexOutOfBoundsException"


def startPage(items: list | None, pageNum: int | None, pageSize: int | None) -> list | None:  # noqa: N802
    """startPage(list, pageNum, pageSize): the page of a list; a null or empty list answers null.
    The boundaries are those of ArrayList.subList: the index is checked, not clamped."""
    if items is None or len(items) == 0:
        return None
    if pageSize is None:  # count % pageSize: unboxed into an int
        raise NullPointerException(None)
    count = len(items)  # 记录总数
    try:
        pageCount = count // pageSize if count % pageSize == 0 else count // pageSize + 1
    except ZeroDivisionError:
        raise JavaError("/ by zero", "java.lang.ArithmeticException") from None
    if pageNum is None:  # pageNum.equals(pageCount)
        raise NullPointerException(None)
    fromIndex = (pageNum - 1) * pageSize
    if pageNum != pageCount:
        toIndex = fromIndex + pageSize
    else:
        toIndex = count
    if fromIndex < 0:
        raise JavaError("fromIndex = " + str(fromIndex), OUT_OF_BOUNDS)
    if toIndex > count:
        raise JavaError("toIndex = " + str(toIndex), OUT_OF_BOUNDS)
    if fromIndex > toIndex:
        raise JavaError(f"fromIndex({fromIndex}) > toIndex({toIndex})", "java.lang.IllegalArgumentException")
    return items[fromIndex:toIndex]
