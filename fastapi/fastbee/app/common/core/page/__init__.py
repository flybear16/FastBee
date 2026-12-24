"""com.fastbee.common.core.page.PageDomain and TableSupport: the page the request asks for."""

from __future__ import annotations

from fastbee.mybatis.pagehelper import to_int
from fastbee.web.context import require

DEFAULT_PAGE_NUM = 1
DEFAULT_PAGE_SIZE = 2147483647  # Integer.MAX_VALUE


class PageDomain:
    def __init__(self) -> None:
        self.pageNum: int | None = None  # noqa: N803
        self.pageSize: int | None = None  # noqa: N803
        self.orderByColumn: str | None = None  # noqa: N803
        self.isAsc: str | None = "asc"  # noqa: N803
        self.reasonable: bool | None = True

    def build(self) -> tuple[int, int]:
        """PageDomain.build(): the MyBatis-Plus page as (current, size).  A page number at or
        below 1 is the first page."""
        page_num = self.pageNum if self.pageNum is not None else DEFAULT_PAGE_NUM
        page_size = self.pageSize if self.pageSize is not None else DEFAULT_PAGE_SIZE
        if page_num <= 0:
            page_num = DEFAULT_PAGE_NUM
        current = page_num if page_num > 1 else 1
        return current, page_size


class TableSupport:
    @staticmethod
    def buildPageRequest() -> PageDomain:  # noqa: N802
        query = require().query()
        domain = PageDomain()
        domain.pageNum = to_int(query.get("pageNum"), 1)
        domain.pageSize = to_int(query.get("pageSize"), 10)
        domain.orderByColumn = query.get("orderByColumn") or None
        domain.isAsc = query.get("isAsc") or None
        domain.reasonable = None
        return domain


def page_of(page_no: int, page_size: int, items: list) -> list:
    """hutool CollUtil.page(pageNo, pageSize, list): the page numbered from 0, empty beyond the
    end and for a size that is not positive."""
    if not items:
        return []
    size = len(items)
    start = page_no * page_size
    if start > size - 1:
        return []
    if start < 0:
        start = 0
    end = min(start + page_size, size)
    if end < start:
        return []
    return items[start:end]
