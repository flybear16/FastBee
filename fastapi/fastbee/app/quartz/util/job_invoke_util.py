"""com.fastbee.quartz.util.JobInvokeUtil (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/util/JobInvokeUtil.java):
a system job's invoke target read, and checked against the classes, methods and parameter types
allowed.  invokeMethod, which runs the target, comes with the runtime."""

from __future__ import annotations

import math
import re
from typing import Any

from fastbee.app.common.constant import constants
from fastbee.app.common.utils import string_utils
from fastbee.web.errors import ServiceException
from fastbee.web.text import java_parse_double, java_trim

RY_TASK_CLASS = "com.fastbee.quartz.task.RyTask"
DEVICE_JOB_CLASS = "com.fastbee.data.service.impl.DeviceJob"
_IDENT = r"[A-Za-z_$][A-Za-z0-9_$]*"  # Java's \w in a pattern: ASCII letters, digits, _ and $
INVOCATION = re.compile(rf"({_IDENT}(?:\.{_IDENT})*)\.({_IDENT})(?:\s*\((.*)\))?", re.S)
INTEGER = re.compile(r"[+-]?[0-9]+")
LONG = re.compile(r"[+-]?[0-9]+L")
DOUBLE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?D")
ALLOWED_METHODS = {
    (RY_TASK_CLASS, "ryNoParams"): [],
    (RY_TASK_CLASS, "ryParams"): ["String"],
    (RY_TASK_CLASS, "ryMultipleParams"): ["String", "Boolean", "Long", "Double", "Integer"],
    (DEVICE_JOB_CLASS, "updateSipDeviceOnlineStatus"): ["Integer"],
    (DEVICE_JOB_CLASS, "syncDeviceStatus"): [],
}


class Invocation:
    def __init__(self, target: str, method: str, arguments: list[list[Any]]):
        self.target = target
        self.method = method
        self.arguments = arguments


class JobInvokeUtil:
    @staticmethod
    def invokeMethod(sysJob) -> None:  # noqa: N802
        """The target run, as the job classes call it: parsed, validated, and the method invoked on
        the bean the target names.  A method or type the bean lacks is an error of the invocation,
        as NoSuchMethodException is."""
        invocation = JobInvokeUtil._parseInvocation(sysJob.invokeTarget)
        class_name = JobInvokeUtil._validateInvocation(invocation)
        bean_name = "ryTask" if class_name == RY_TASK_CLASS else "deviceJob"
        bean = JobInvokeUtil._spring_bean(bean_name)
        if class_name != bean.__java_name__:
            raise ServiceException("任务Bean类型与允许的任务类不匹配")
        method = getattr(bean, invocation.method)
        method(*JobInvokeUtil.getMethodParamsValue(invocation.arguments))

    @staticmethod
    def _spring_bean(beanName: str):  # noqa: N802
        """SpringUtils.getBean(name): the component the name is registered under."""
        from fastbee.web import container

        if beanName == "ryTask":
            return container.bean(RY_TASK_CLASS)
        return container.bean(DEVICE_JOB_CLASS)

    @staticmethod
    def validateInvokeTarget(invokeTarget: str | None) -> None:  # noqa: N802
        JobInvokeUtil._validateInvocation(JobInvokeUtil._parseInvocation(invokeTarget))

    @staticmethod
    def isValidClassName(name: str | None) -> bool:  # noqa: N802
        return name is not None and re.fullmatch(rf"(?:{_IDENT}\.){{2,}}{_IDENT}", name) is not None

    @staticmethod
    def getBeanName(invokeTarget: str | None) -> str:  # noqa: N802
        return JobInvokeUtil._parseInvocation(invokeTarget).target

    @staticmethod
    def getMethodName(invokeTarget: str | None) -> str:  # noqa: N802
        return JobInvokeUtil._parseInvocation(invokeTarget).method

    @staticmethod
    def getMethodParams(invokeTarget: str | None) -> list[list[Any]] | None:  # noqa: N802
        arguments = JobInvokeUtil._parseInvocation(invokeTarget).arguments
        return None if not arguments else arguments

    @staticmethod
    def getMethodParamsType(methodParams: list[list[Any]] | None) -> list[str]:  # noqa: N802
        return [] if methodParams is None else [argument[1] for argument in methodParams]

    @staticmethod
    def getMethodParamsValue(methodParams: list[list[Any]] | None) -> list[Any]:  # noqa: N802
        return [] if methodParams is None else [argument[0] for argument in methodParams]

    @staticmethod
    def _validateInvocation(invocation: Invocation) -> str:
        class_name = invocation.target
        if class_name == "ryTask":
            class_name = RY_TASK_CLASS
        elif class_name == "deviceJob":
            class_name = DEVICE_JOB_CLASS
        if class_name not in constants.JOB_WHITELIST_STR or string_utils.containsAnyIgnoreCase(
            class_name, *constants.JOB_ERROR_STR
        ):
            raise ServiceException("任务调用目标不在允许列表中")
        expected = ALLOWED_METHODS.get((class_name, invocation.method))
        if expected is None or expected != JobInvokeUtil.getMethodParamsType(invocation.arguments):
            raise ServiceException("任务调用方法或参数类型不在允许列表中")
        return class_name

    @staticmethod
    def _parseInvocation(invokeTarget: str | None) -> Invocation:
        if string_utils.isBlank(invokeTarget) or len(invokeTarget) > 500:
            raise ServiceException("任务调用目标为空或超过500个字符")
        matcher = INVOCATION.fullmatch(java_trim(invokeTarget))
        if matcher is None:
            raise ServiceException("任务调用格式不正确")
        return Invocation(matcher.group(1), matcher.group(2), JobInvokeUtil._parseArguments(matcher.group(3)))

    @staticmethod
    def _parseArguments(parameters: str | None) -> list[list[Any]]:
        arguments: list[list[Any]] = []
        if string_utils.isBlank(parameters):
            return arguments
        quote = ""
        start = 0
        for i, current in enumerate(parameters):
            if quote:
                if current == quote:
                    quote = ""
            elif current in ("'", '"'):
                quote = current
            elif current == ",":
                arguments.append(JobInvokeUtil._parseArgument(java_trim(parameters[start:i])))
                start = i + 1
        if quote:
            raise ServiceException("任务字符串参数的引号不完整")
        arguments.append(JobInvokeUtil._parseArgument(java_trim(parameters[start:])))
        return arguments

    @staticmethod
    def _parseArgument(value: str) -> list[Any]:
        if len(value) >= 2 and value[0] in ("'", '"'):
            quote = value[0]
            if value.find(quote, 1) != len(value) - 1:
                raise ServiceException("任务字符串参数格式不正确")
            return [value[1:-1], "String"]
        if value.lower() == "true" or value.lower() == "false":
            return [value.lower() == "true", "Boolean"]
        try:
            if LONG.fullmatch(value):
                return [_long(value[:-1]), "Long"]
            if DOUBLE.fullmatch(value):
                number = java_parse_double(value[:-1])
                if math.isfinite(number):
                    return [number, "Double"]
            if INTEGER.fullmatch(value):
                return [_int(value), "Integer"]
        except ValueError:
            raise ServiceException("任务数值参数超出允许范围") from None
        raise ServiceException("任务参数必须为字符串、布尔值或有效数值")


def _int(text: str) -> int:
    value = int(text)
    if not -(2**31) <= value < 2**31:
        raise ValueError(text)
    return value


def _long(text: str) -> int:
    value = int(text)
    if not -(2**63) <= value < 2**63:
        raise ValueError(text)
    return value
