"""com.fastbee.common.core.domain.CommonResult's static factories: success(data), error(...) and
the two ServiceException readers.  The generated common_result.py holds the bean only."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.core.domain.common_result import CommonResult
from fastbee.web.errors import JavaError, ServiceException

SUCCESS_CODE = 0  # GlobalErrorCodeConstants.SUCCESS.getCode()


def success(data: Any = None) -> CommonResult:
    """CommonResult.success(T): code 0, the data, an empty msg."""
    result = CommonResult()
    result.code = SUCCESS_CODE
    result.data = data
    result.msg = ""
    return result


def error(code: int | None = None, msg: str | None = None) -> CommonResult:
    """CommonResult.error(Integer, String): Assert.isTrue(!isSuccess(code), "code 必须是错误的！")."""
    if code == SUCCESS_CODE:  # isSuccess is Integer 0.equals(code): null is not success and passes
        raise JavaError("code 必须是错误的！", "java.lang.IllegalArgumentException")
    result = CommonResult()
    result.code = code
    result.msg = msg
    return result


def error_of_code(error_code: Any) -> CommonResult:
    """CommonResult.error(ErrorCode): the code and the msg of an ErrorCode."""
    return error(error_code.code, error_code.msg)


def error_of_result(result: CommonResult) -> CommonResult:
    """CommonResult.error(CommonResult<?>)."""
    return error(result.code, result.msg)


def error_of_service_exception(serviceException: ServiceException) -> CommonResult:
    """CommonResult.error(ServiceException): the exception's code and message."""
    return error(serviceException.code, serviceException.message)
