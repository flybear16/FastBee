"""com.fastbee.ruleEngine.core.FlowLogExecutor (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/core/FlowLogExecutor.java):
the executor wrapper that prints the before/after trail of one chain run into the logger the
request id names — ``script`` for the script/D... requests (logback writes D:/logs/rule/script.log),
``scene`` for the scene ones, the class logger otherwise."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.ruleEngine.core.FlowLogExecutor")

script_logger = logging.getLogger("script")  # noqa: N816
scene_logger = logging.getLogger("scene")  # noqa: N816


class FlowLogExecutor:
    def __init__(self) -> None:
        self.flowExecutor = container.bean("com.yomahub.liteflow.core.FlowExecutor")  # noqa: N815

    def execute2Resp(self, chainId, param, *contextBeanArray):  # noqa: N802, A002
        self.printContextBean(*contextBeanArray)
        response = self.flowExecutor.execute2Resp(chainId, param, *contextBeanArray)
        self.printResponse(response)
        return response

    def execute2RespWithRid(self, chainId, param, requestId, *contextBeanArray):  # noqa: N802, A002
        self.printContextBeanWithRid(requestId, *contextBeanArray)
        response = self.flowExecutor.execute2RespWithRid(chainId, param, requestId, *contextBeanArray)
        self.printResponseWithRid(requestId, response)
        return response

    def printContextBean(self, *contextBeanArray) -> None:
        log.info("=====+>规则引擎执行前，上下文变量值")
        for contextBean in contextBeanArray:  # noqa: N806
            log.info("上下文数值：%s", contextBean)
        log.info("=====+>规则引擎正在执行......")

    def printContextBeanWithRid(self, requestId, *contextBeanArray) -> None:  # noqa: A002
        ruleLogger = _rule_logger(requestId)  # noqa: N806
        if ruleLogger is None:
            return
        ruleLogger.info("[%s]=====+>规则引擎执行前，上下文变量值", requestId)
        for contextBean in contextBeanArray:  # noqa: N806
            ruleLogger.info("[%s]=====+>上下文数值：%s", requestId, contextBean)
        ruleLogger.info("[%s]=====+>规则引擎正在执行......", requestId)

    def printResponse(self, response) -> None:
        if not response.isSuccess():
            e = response.getCause()
            log.error("=====+>报错信息：%s", e)
        else:
            # 每个步骤执行时间
            log.info("=====+>步骤：%s", response.getExecuteStepStrWithTime())

    def printResponseWithRid(self, requestId, response) -> None:  # noqa: A002
        ruleLogger = _rule_logger(requestId)  # noqa: N806
        if ruleLogger is None:
            return
        if requestId.split("/")[0] == "script":
            from fastbee.app.ruleEngine.context.msg_context import MsgContext

            msgContext = response.getContextBean(MsgContext)  # noqa: N806
            if msgContext is not None:
                ruleLogger.info("[%s]=====+>执行后，msgContext：%s", requestId, msgContext)
        if not response.isSuccess():
            e = response.getCause()
            ruleLogger.error("[%s]=====+>报错信息：%s", requestId, e)
        else:
            # 每个步骤执行时间
            ruleLogger.info("[%s]=====+>步骤：%s", requestId, response.getExecuteStepStrWithTime())
            ruleLogger.info("[%s]=====+>执行完成！", requestId)


def _rule_logger(requestId: str):  # noqa: N803
    """The logger the request id's first segment names; a shorter id logs nowhere (the Java
    method's parts.length >= 2 guard)."""
    parts = requestId.split("/") if requestId else []
    if len(parts) < 2:
        return None
    if parts[0] == "script":
        return script_logger
    if parts[0] == "scene":
        return scene_logger
    return log
