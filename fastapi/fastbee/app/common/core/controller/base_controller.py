"""com.fastbee.common.core.controller.BaseController: paging, the table answer and the login user
that every controller has."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant.cache_constants import LOGIN_USERID_KEY
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.security_utils import getLoginUser as _securityLoginUser
from fastbee.mybatis import pagehelper
from fastbee.mybatis.engine import Page
from fastbee.web import container
from fastbee.web.errors import JavaError
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class BaseController:
    # initBinder registers a Date editor (DateUtils.parseDate); binding.py converts a Date the same way.

    def startPage(self) -> None:
        pagehelper.startPage()

    def startOrderBy(self) -> None:
        pagehelper.startOrderBy()

    def clearPage(self) -> None:
        pagehelper.clearPage()

    def getDataTable(self, rows: list, total: int | None = None) -> TableDataInfo:
        """new PageInfo(list).getTotal(): the count of a paged list, the size of any other."""
        if total is None:
            total = rows.total if isinstance(rows, Page) else len(rows)
        return TableDataInfo(rows=rows, total=total, code=200, msg=message("query.success"))

    def success(self, msg: Any = "操作成功", data: Any = None) -> AjaxResult:
        """Java's success(data), success(message) or success(message, data): a String is the
        message, anything else the data.  A null read as data (success(dept) with no department)
        still answers 操作成功, so null is the data here."""
        return AjaxResult.success(msg, data)

    def error(self, msg: str = "操作失败", data: Any = None) -> AjaxResult:
        return AjaxResult.error(msg, data)

    def warn(self, msg: str) -> AjaxResult:
        return AjaxResult.warn(msg)

    def toAjax(self, rows: int | bool) -> AjaxResult:
        """rows > 0, or a true flag, is 操作成功; anything else is 操作失败."""
        return AjaxResult.success() if (rows if isinstance(rows, bool) else rows > 0) else AjaxResult.error()

    def redirect(self, url: str) -> Any:
        """A view name: the RedirectView answers a 302 to the url."""
        from fastbee.web.views import View

        return View(string_utils.format("redirect:{}", url))

    def getLoginUser(self) -> Any:
        """The session's user, read again from the cache the token service keeps by user id."""
        loginUser = _securityLoginUser()
        userId = loginUser.userId
        if userId is None:
            return loginUser
        return container.bean("com.fastbee.common.core.redis.RedisCache").getCacheObject(
            LOGIN_USERID_KEY + str(userId)
        )

    def getUserId(self) -> int:
        return self._of_login_user("userId")

    def getDeptId(self) -> int:
        return self._of_login_user("deptId")

    def getUsername(self) -> str:
        return self._of_login_user("username")

    def _of_login_user(self, name: str) -> Any:
        user = self.getLoginUser()
        if user is None:  # a missing cache entry makes Java dereference null
            raise JavaError(None, "java.lang.NullPointerException")
        return getattr(user, name)
