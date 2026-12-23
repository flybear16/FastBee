"""Exceptions and the GlobalExceptionHandler mapping.

Every handled exception becomes HTTP 200 with `{"msg": ..., "code": ...}`, as in
fastbee-framework/.../web/exception/GlobalExceptionHandler.java. Raise the exception class
whose Java counterpart the ported code would raise; `handle()` writes the same body.
"""

from __future__ import annotations

import traceback
from zlib import crc32

from fastbee.web.jackson import AjaxResult, dumps


class ServiceException(Exception):
    """fastbee.common.exception.ServiceException: an optional Integer code, else 500."""

    def __init__(self, message: str | None = None, code: int | None = None):
        super().__init__(message)
        self.message = message
        self.code = code


class UtilException(Exception):
    """RuoYi UtilException (RuntimeException): SqlUtil's order-by guard raises it."""


class AccessDenied(Exception):
    """org.springframework.security.access.AccessDeniedException from a failed @PreAuthorize."""


class MethodNotSupported(Exception):
    """HttpRequestMethodNotSupportedException: Spring's text, for example Request method 'POST' not supported."""

    def __init__(self, method: str):
        super().__init__(f"Request method '{method}' not supported")


class MissingPathVariable(Exception):
    def __init__(self, name: str):
        super().__init__(f"请求路径中缺少必需的路径变量[{name}]")


class TypeMismatch(Exception):
    """MethodArgumentTypeMismatchException for a @RequestParam or @PathVariable, as GlobalExceptionHandler
    reports it: the type by Class.getName(), the value as EscapeUtil.clean(Convert.toStr(value))."""

    def __init__(self, name: str, java_type: str, value: str | list[str]):
        from fastbee.app.common.utils.html.escape_util import (
            clean,  # imported here: escape_util imports this module
        )

        self.message = f"请求参数类型不匹配，参数[{name}]要求类型为：'{java_type}'，但输入值为：'{clean(_to_str(value))}'"
        super().__init__(self.message)


def _to_str(value: str | list[str]) -> str:
    """Convert.toStr of the value that failed to convert. A String[] prints as Object.toString() does, with an
    identity hash the oracle never repeats; here a crc32 of the values, so a run can be repeated."""
    if isinstance(value, str):
        return value
    return f"[Ljava.lang.String;@{crc32('\x00'.join(value).encode()):x}"


class BindFailure(Exception):
    """A Spring binding or message-reading failure whose text is already the final message."""

    def __init__(self, message: str | None):
        super().__init__(message)
        self.message = message


class JsonBodyError(BindFailure):
    """HttpMessageNotReadableException: Jackson's parse or mapping message, passed through."""


class JavaError(Exception):
    """Any other Java RuntimeException (NullPointerException, ArrayIndexOutOfBoundsException,
    IllegalArgumentException), carrying the class name and the text e.getMessage() returns."""

    def __init__(self, message: str | None, java_class: str = "java.lang.RuntimeException"):
        super().__init__(message)
        self.message = message
        self.java_class = java_class


class NullPointerException(JavaError):
    """java.lang.NullPointerException, raised where the ported code unboxes a null or asks for a
    member of one; on JDK 8 it carries no message."""

    def __init__(self, message: str | None = None):
        super().__init__(message, "java.lang.NullPointerException")


class JavaBaseException(Exception):
    """fastbee.common.exception.base.BaseException: a module, an i18n code and its arguments.
    getMessage() looks the text up when it is read, in the locale of the request that reads it."""

    def __init__(
        self, module: str | None, code: str | None, args: tuple = (), default_message: str | None = None
    ):
        super().__init__(code)
        self.module, self.code, self.java_args, self.default_message = module, code, args, default_message

    @property
    def message(self) -> str | None:
        from fastbee.app.common.utils.string_utils import isEmpty
        from fastbee.web.i18n import message

        text = None
        if not isEmpty(self.code):
            text = message(self.code, *self.java_args)
        return text if text is not None else self.default_message


class UserException(JavaBaseException):
    """fastbee.common.exception.user.UserException: module "user", no default message."""

    def __init__(self, code: str | None, args: tuple = ()):
        super().__init__("user", code, args)


class BlackListException(UserException):
    def __init__(self):
        super().__init__("login.blocked")


class CaptchaException(UserException):
    def __init__(self):
        super().__init__("user.jcaptcha.error")


class CaptchaExpireException(UserException):
    def __init__(self):
        super().__init__("user.jcaptcha.expire")


class UserNotExistsException(UserException):
    def __init__(self):
        super().__init__("user.not.exists")


class UserPasswordNotMatchException(UserException):
    def __init__(self):
        super().__init__("user.password.not.match")


class UserPasswordRetryLimitExceedException(UserException):
    def __init__(self, retry_limit_count: int, lock_time: int):
        super().__init__("user.password.retry.limit.exceed", (retry_limit_count, lock_time))


def null_dereference(exc: BaseException) -> bool:
    """A Python error that is a NullPointerException in Java: a field, an item or a call through
    None.  On JDK 8 that exception has no message."""
    return isinstance(exc, (AttributeError, TypeError)) and "NoneType" in str(exc)


def get_message(exc: BaseException) -> str | None:
    """e.getMessage() inside a handler's catch (Exception e): the message of the Java exceptions the
    port raises, none for a null dereference (JDK 8 writes no text for it), the text of the rest."""
    if hasattr(exc, "message"):
        return exc.message
    return None if null_dereference(exc) else str(exc) or None


def stack_trace(exc: BaseException) -> str:
    """What printStackTrace writes for an exception: the class, ": message" when it has one, then
    the frames.  The frames are the port's own (the Java ones cannot be known); the harness
    compares the first line only."""
    if isinstance(exc, JavaError):
        java_class = exc.java_class
    elif null_dereference(exc):
        java_class = "java.lang.NullPointerException"
    else:
        java_class = "java.lang.RuntimeException"
    text = getattr(exc, "message", None)
    head = java_class + (": " + text if text else "")
    frames = [
        f"\tat {frame.name}({frame.filename}:{frame.lineno})"
        for frame in traceback.extract_tb(exc.__traceback__)
    ]
    return "\n".join([head, *frames])


def handle(exc: BaseException) -> str:
    """The response body the Java backend writes for this exception (HTTP 200)."""
    if isinstance(exc, ServiceException):
        return dumps(AjaxResult.error(exc.message, code=exc.code if exc.code is not None else 500))
    if isinstance(exc, AccessDenied):
        return dumps(AjaxResult.error("没有权限，请联系管理员授权", code=403))
    if isinstance(exc, (MethodNotSupported, MissingPathVariable, TypeMismatch, BindFailure, UtilException)):
        return dumps(AjaxResult.error(str(exc)))
    if isinstance(exc, JavaBaseException):  # handleException: AjaxResult.error(e.getMessage())
        return dumps(AjaxResult.error(exc.message))
    if isinstance(exc, JavaError):  # RuntimeException handler: e.getMessage(), which may be null
        return dumps(AjaxResult.error(exc.message))
    if null_dereference(exc):
        return dumps(
            AjaxResult.error(None)
        )  # a field read through null: NullPointerException, no message on JDK 8
    message = str(exc) if str(exc) else None
    return dumps(AjaxResult.error(message))
