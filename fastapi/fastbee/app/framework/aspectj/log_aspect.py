"""com.fastbee.framework.aspectj.LogAspect (springboot/fastbee-framework/src/main/java/com/fastbee/framework/aspectj/LogAspect.java):
the operation log of a handler that carries @Log.

The aspect starts a clock before the handler and, after the handler returns or throws, builds one
SysOperLog and queues its insertion through AsyncManager.  The handler's arguments and its
answer are written with fastjson2, without class names and without the properties the annotation
names (and the four passwords, always).  What the request carried as form or query parameters is
written instead, unless there were none.

The annotation's arguments come from the endpoint inventory as the source spelled them; `Log`
reads them.  A handler that throws with no message has Java print its stack trace into
error_msg: this port prints the Python trace, which differs in every line.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastbee import fastjson
from fastbee.app.common.enums.business_status import BusinessStatus
from fastbee.app.common.enums.business_type import BusinessType
from fastbee.app.common.enums.operator_type import OperatorType
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.ip import ip_utils
from fastbee.app.common.utils.security_utils import getLoginUser
from fastbee.app.framework.manager.async_manager import me
from fastbee.app.framework.manager.factory.async_factory import AsyncFactory
from fastbee.app.system.domain.sys_oper_log import SysOperLog
from fastbee.web import errors
from fastbee.web.context import require
from fastbee.web.jackson import HashMap
from fastbee.web.servlet import HttpServletRequest, HttpServletResponse, MultipartFile

log = logging.getLogger("fastbee")

EXCLUDE_PROPERTIES = ("password", "oldPassword", "newPassword", "confirmPassword")


class Log:
    """One @Log annotation as the inventory has it."""

    def __init__(self, annotation: dict):
        self.title: str = _string(annotation.get("title"), "")
        self.businessType: str = (annotation.get("businessType") or "BusinessType.OTHER").split(".")[-1]
        self.operatorType: str = (annotation.get("operatorType") or "OperatorType.MANAGE").split(".")[-1]
        self.isSaveRequestData: bool = annotation.get("isSaveRequestData", "true") != "false"
        self.isSaveResponseData: bool = annotation.get("isSaveResponseData", "true") != "false"
        names = annotation.get("excludeParamNames", [])
        self.excludeParamNames: tuple = tuple(names) if isinstance(names, list) else (names,)

    def excludes(self) -> tuple:
        return EXCLUDE_PROPERTIES + self.excludeParamNames


def _string(raw: Any, default: str) -> str:
    """A string literal of the source, without its quotes; a value that is not one as it is."""
    if raw is None:
        return default
    text = str(raw)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" else text


def around(endpoint, arguments: list, invoke) -> Any:
    """@Before, @AfterReturning and @AfterThrowing around the handler call."""
    started = time.monotonic_ns() // 1_000_000
    try:
        result = invoke()
    except Exception as error:
        handleLog(endpoint, Log(endpoint.annotation("Log")), arguments, error, None, started)
        raise
    handleLog(endpoint, Log(endpoint.annotation("Log")), arguments, None, result, started)
    return result


def error_message(error: Exception) -> str:
    """Convert.toStr(e.getMessage(), ExceptionUtil.getExceptionMessage(e)): the message when the
    exception has one, else what printStackTrace writes.  An exception of the port that reads a
    field through null is a NullPointerException in Java, which has no message on JDK 8."""
    message = (
        error.message
        if hasattr(error, "message")
        else None
        if errors.null_dereference(error)
        else str(error) or None
    )
    return message if message is not None else errors.stack_trace(error)


def handleLog(
    endpoint, controllerLog: Log, arguments: list, error: Exception | None, jsonResult: Any, started: int
) -> None:
    try:
        request = require().request
        loginUser = getLoginUser()
        operLog = SysOperLog()
        operLog.status = BusinessStatus.SUCCESS.ordinal
        operLog.operIp = ip_utils.current_ip()
        operLog.operUrl = string_utils.substring(request.getRequestURI(), 0, 255)
        if loginUser is not None:
            operLog.operName = loginUser.username
            currentUser = loginUser.user
            if currentUser is not None and currentUser.dept is not None:
                operLog.deptName = currentUser.dept.deptName
        if error is not None:
            operLog.status = BusinessStatus.FAIL.ordinal
            operLog.errorMsg = string_utils.substring(error_message(error), 0, 2000)
        operLog.method = f"{endpoint.controller}.{endpoint.action}()"
        operLog.requestMethod = request.getMethod()
        getControllerMethodDescription(controllerLog, operLog, arguments, jsonResult)
        operLog.costTime = time.monotonic_ns() // 1_000_000 - started
        me().execute(AsyncFactory.recordOper(operLog))
    except Exception as exp:  # the aspect never fails the request
        log.error("异常信息:%s", exp)


def getControllerMethodDescription(
    controllerLog: Log, operLog: SysOperLog, arguments: list, jsonResult: Any
) -> None:  # noqa: N802
    operLog.businessType = getattr(BusinessType, controllerLog.businessType).ordinal
    operLog.title = controllerLog.title
    operLog.operatorType = getattr(OperatorType, controllerLog.operatorType).ordinal
    if controllerLog.isSaveRequestData:
        setRequestValue(operLog, arguments, controllerLog.excludeParamNames)
    if controllerLog.isSaveResponseData and jsonResult is not None:
        operLog.jsonResult = string_utils.substring(fastjson.dumps(jsonResult, class_names=False), 0, 2000)


def setRequestValue(operLog: SysOperLog, arguments: list, excludeParamNames: tuple) -> None:  # noqa: N802
    paramsMap = getParamMap()
    requestMethod = operLog.requestMethod
    if string_utils.isEmpty(paramsMap) and requestMethod in ("PUT", "POST", "DELETE"):
        params = argsArrayToString(arguments, excludeParamNames)
        operLog.operParam = string_utils.substring(params, 0, 2000)
    else:
        operLog.operParam = string_utils.substring(
            fastjson.dumps(
                paramsMap, EXCLUDE_PROPERTIES + excludeParamNames, class_names=False, filtered=True
            ),
            0,
            2000,
        )


def getParamMap() -> HashMap:
    """ServletUtils.getParamMap: each parameter with its values joined by commas, in a HashMap."""
    return HashMap({key: ",".join(values) for key, values in require().request.getParameterMap().items()})


def argsArrayToString(paramsArray: list | None, excludeParamNames: tuple) -> str:  # noqa: N802
    params = ""
    if paramsArray:
        for o in paramsArray:
            if o is not None and not isFilterObject(o):
                try:
                    params += (
                        fastjson.dumps(
                            o, EXCLUDE_PROPERTIES + excludeParamNames, class_names=False, filtered=True
                        )
                        + " "
                    )
                except Exception:
                    pass
    return params.strip()


def isFilterObject(o: Any) -> bool:  # noqa: N802
    if isinstance(o, (list, tuple)):
        return bool(o) and _is_multipart(o[0])
    if isinstance(o, dict):
        return bool(o) and _is_multipart(next(iter(o.values())))
    return _is_multipart(o) or isinstance(o, (HttpServletRequest, HttpServletResponse))


def _is_multipart(value: Any) -> bool:
    return isinstance(value, MultipartFile)
