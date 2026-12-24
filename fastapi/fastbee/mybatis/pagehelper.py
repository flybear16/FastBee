"""PageHelper emulation: arm a page from request parameters, apply it to the
next select on the thread.

The Java chain is ``BaseController.startPage()`` -> ``PageUtils.startPage()`` ->
``TableSupport.buildPageRequest()`` -> ``PageHelper.startPage(pageNum, pageSize,
orderBy).setReasonable(reasonable)`` (docs/notes/data-access-anatomy.md section 4).
The observed SQL shapes (docs/notes/runtime-observations.md, "PageHelper 的真实 SQL"):

- count: select list replaced by ``count(0)``, top-level ``order by`` dropped,
  keywords printed the way jsqlparser prints them (``SELECT count(0) FROM ... WHERE ...``);
  when the top level carries distinct / group by / union the query wraps:
  ``select count(0) from (...) tmp_count``.
- page: the original SQL with `` order by <orderBy>`` and `` LIMIT ?,?`` appended,
  offset a long, size an int; ``pageNum=9999`` clamps to the last page (reasonable
  defaults true through ``PageDomain.getReasonable()``).
- ``SqlUtil.escapeOrderBySql`` allows only ``[a-zA-Z0-9_ ,.]`` up to 500 characters
  and raises ``参数不符合规范，不能进行查询`` otherwise.
"""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass

from fastbee.web.context import require


class SqlUtilError(Exception):
    """common UtilException raised by SqlUtil.escapeOrderBySql."""


@dataclass
class ArmedPage:
    page_num: int
    page_size: int
    order_by: str | None = None
    reasonable: bool = True
    order_only: bool = False  # PageHelper.orderBy(): order by without limit or count

    @property
    def needs_limit(self) -> bool:
        """A page query for every armed page: a size of 0 or less gives LIMIT 0, so no rows
        (pageSizeZero is not set: the size is not read as "everything")."""
        return not self.order_only

    @property
    def needs_count(self) -> bool:
        return not self.order_only


_local = threading.local()


def startPage() -> None:
    """PageUtils.startPage(): read the request parameters and arm one page."""
    query = require().query()
    order_by = build_order_by(query)
    _arm(
        ArmedPage(
            page_num=to_int(query.get("pageNum"), 1),
            page_size=to_int(query.get("pageSize"), 10),
            order_by=order_by or None,
            reasonable=read_reasonable(query),
        )
    )


def startOrderBy() -> None:
    """BaseController.startOrderBy(): PageHelper.orderBy(orderBy), no limit, no count."""
    query = require().query()
    order_by = build_order_by(query)
    if order_by:
        _arm(ArmedPage(page_num=0, page_size=0, order_by=order_by, order_only=True))


def clearPage() -> None:
    _local.page = None


def consume() -> ArmedPage | None:
    """The armed page applies to the next select on this thread only."""
    page = getattr(_local, "page", None)
    _local.page = None
    return page


def build_order_by(query: dict[str, str]) -> str:
    """PageDomain.getOrderBy() + SqlUtil.escapeOrderBySql, exactly."""
    column = query.get("orderByColumn") or None
    is_asc = query.get("isAsc") or None
    if is_asc:  # PageDomain.setIsAsc replaces only these exact words
        if is_asc == "ascending":
            is_asc = "asc"
        elif is_asc == "descending":
            is_asc = "desc"
    else:
        is_asc = "asc"  # the PageDomain field default
    if not column:
        return ""
    order_by = f"{to_under_score_case(column)} {is_asc}"
    if not re.fullmatch(r"[a-zA-Z0-9_ ,.]+", order_by):
        raise SqlUtilError("参数不符合规范，不能进行查询")
    if len(order_by) > 500:
        raise SqlUtilError("参数已超过最大限制，不能进行查询")
    return order_by


def read_reasonable(query: dict[str, str]) -> bool:
    """Convert.toBool of the parameter; absent or unparsable -> PageDomain's true default."""
    raw = query.get("reasonable")
    if raw is None:
        return True
    lowered = raw.strip().lower()
    return lowered not in ("false", "0", "no", "n", "off")


def to_int(raw: str | None, default: int) -> int:
    """common Convert.toInt(value, default)."""
    if raw is None or not raw.strip():
        return default
    try:
        return int(float(raw))
    except ValueError:
        return default


def clamp_page_num(total: int, page: ArmedPage) -> int:
    """Reasonable hike after the count: below one -> 1, past the end -> last page."""
    if not page.reasonable or page.page_size <= 0:
        return page.page_num
    pages = max(1, math.ceil(total / page.page_size))
    if page.page_num < 1:
        return 1
    if page.page_num > pages:
        return pages
    return page.page_num


# ---------------------------------------------------------------- SQL rewrite


_TOP_KEYWORDS = {
    "SELECT",
    "DISTINCT",
    "FROM",
    "JOIN",
    "LEFT",
    "RIGHT",
    "INNER",
    "OUTER",
    "CROSS",
    "ON",
    "WHERE",
    "AND",
    "OR",
    "NOT",
    "IN",
    "IS",
    "NULL",
    "LIKE",
    "AS",
    "BETWEEN",
    "EXISTS",
    "GROUP",
    "BY",
    "HAVING",
    "ORDER",
    "ASC",
    "DESC",
    "UNION",
    "ALL",
    "LIMIT",
    "OFFSET",
    "CASE",
    "WHEN",
    "THEN",
    "ELSE",
    "END",
}


def count_sql(sql: str) -> str:
    """The count query: PageHelper's smart count for the shapes the mappers use.

    ``sql`` is the rendered statement text with named parameters. A top-level
    distinct, group by or union wraps; otherwise the select list becomes
    ``count(0)`` and a top-level ``order by`` is dropped, with the structural
    keywords uppercased and the commas of expression lists followed by a
    space, the way jsqlparser reprints them.
    """
    top_level = _top_level_mask(sql)
    lowered = sql.lower()
    if (
        re.search(r"\bunion\b", lowered)
        or _has_top(sql, lowered, r"\bgroup\s+by\b")
        or _has_top(sql, lowered, r"(?<!\w)distinct(?!\w)")
    ):
        return _space_commas(f"select count(0) from ({sql}) tmp_count")

    from_match = None
    for match in re.finditer(r"\bfrom\b", lowered):
        if top_level[match.start()]:
            from_match = match
            break
    if from_match is None:
        return _space_commas(f"select count(0) from ({sql}) tmp_count")

    body = sql[from_match.start() :]
    order = None
    for match in re.finditer(r"\border\s+by\b", body.lower()):
        if top_level[from_match.start() + match.start()]:
            order = match
            break
    if order is not None:
        body = body[: order.start()].rstrip()

    count = f"SELECT count(0) {body}"
    return _space_commas(_uppercase_keywords(count))


def _space_commas(sql: str) -> str:
    """jsqlparser joins the expressions of a list by ", " (a function's arguments, an IN list), so
    a comma it reprints is followed by one space whatever the mapper XML wrote.  A comma inside a
    string literal is not reprinted and stays."""
    out = []
    quoted = False
    for index, char in enumerate(sql):
        out.append(char)
        if char == "'":  # '' inside a literal toggles twice and leaves the literal open
            quoted = not quoted
        elif char == "," and not quoted and (index + 1 == len(sql) or sql[index + 1] not in " \t\r\n"):
            out.append(" ")
    return "".join(out)


def _has_top(sql: str, lowered: str, pattern: str) -> bool:
    return any(_top_level_mask(sql)[m.start()] for m in re.finditer(pattern, lowered))


def _top_level_mask(sql: str) -> list[bool]:
    """True at each character position that sits outside quotes and parentheses."""
    mask = [False] * len(sql)
    depth = 0
    quote: str | None = None
    i = 0
    while i < len(sql):
        ch = sql[i]
        if quote:
            mask[i] = False
            if quote == "'" and ch == "'":
                if i + 1 < len(sql) and sql[i + 1] == "'":  # '' escape inside a literal
                    i += 1
                    mask[i] = False
                else:
                    quote = None
            i += 1
            continue
        if ch == "'":
            quote = "'"
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        mask[i] = depth == 0
        i += 1
    return mask


def _uppercase_keywords(sql: str) -> str:
    """jsqlparser prints structural keywords uppercase and leaves identifiers,
    literals and function names alone (``count(0)`` stays lowercase)."""
    mask = _top_level_mask(sql)

    def replace(match: re.Match) -> str:
        word = match.group(0)
        after = sql[match.end() : match.end() + 1]
        if mask[match.start()] and word.upper() in _TOP_KEYWORDS and after != "(":
            return word.upper()
        return word

    return re.sub(r"[A-Za-z_][A-Za-z0-9_]*", replace, sql)


# ---------------------------------------------------------------- toUnderScoreCase


def to_under_score_case(text: str) -> str:
    """common StringUtils.toUnderScoreCase, char for char (SEPARATOR = '_')."""
    if text is None:
        return None  # type: ignore[return-value]
    out: list[str] = []
    pre_upper = True
    cur_upper = True
    next_upper = True
    for i, ch in enumerate(text):
        pre_upper = text[i - 1].isupper() if i > 0 else False
        cur_upper = ch.isupper()
        if i < len(text) - 1:
            next_upper = text[i + 1].isupper()
        if pre_upper and cur_upper and not next_upper or i != 0 and not pre_upper and cur_upper:
            out.append("_")
        out.append(ch.lower())
    return "".join(out)


def _arm(page: ArmedPage) -> None:
    _local.page = page
