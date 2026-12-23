"""Per-request state, one copy per worker thread.

Spring keeps the request-scoped state in ThreadLocals (PageHelper's armed page, the bound
transaction, LocaleContextHolder, PermissionContextHolder). The handlers here run on worker
threads, so one thread-local ``RequestContext`` carries the same state the same way.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from starlette.requests import Request


class RequestContext:
    __slots__ = ("auth_context", "locale", "login_user", "page", "permission", "request", "statements")

    def __init__(self, request: Request):
        self.request = request
        self.login_user: Any = None  # the LoginUser bean of a valid session
        self.auth_context: Any = (
            None  # AuthenticationContextHolder: the token a login is being checked against
        )
        self.locale: str | None = None  # LocaleContextHolder's locale, set once a handler is found
        self.page: Any = None  # the page PageHelper applies to the next statement
        self.permission: str | None = None  # last permission checked, read by @DataScope
        self.statements: list[tuple[str, tuple]] = []  # (sql, params) executed on this request

    def query(self) -> dict[str, str]:
        """First value of each query parameter, like ServletRequest.getParameterMap()."""
        out: dict[str, str] = {}
        for name, value in self.request.query_params.multi_items():
            out.setdefault(name, value)
        return out


_local = threading.local()


def current() -> RequestContext | None:
    return getattr(_local, "ctx", None)


def require() -> RequestContext:
    ctx = current()
    if ctx is None:  # a service was called outside a request
        raise RuntimeError("no request context on this thread")
    return ctx


@contextmanager
def request_scope(request: Request) -> Iterator[RequestContext]:
    left = getattr(_local, "ctx", None)
    if left is not None:  # state leaked from an earlier request on this thread
        raise RuntimeError(f"request context left over on thread {threading.current_thread().name}")
    ctx = _local.ctx = RequestContext(request)
    try:
        yield ctx
    finally:
        _local.ctx = None
