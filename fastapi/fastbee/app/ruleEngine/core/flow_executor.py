"""com.yomahub.liteflow.core.FlowExecutor (liteflow-core 2.12.2), the slice the data-flow rule
path runs on: execute2RespWithRid over a chain LiteFlowChainELBuilder built as THEN(scriptId),
the slot binding of the context beans (the lower-first simple class name — DataBus binds the
MsgContext as ``msgContext``, confirmed in the jar), the requestId thread-local and the
LiteflowResponse the FlowLogExecutor prints from.  No EL grammar: the rule path's only chain
shape is THEN(one script node), so the chain build is the node's existence check."""

from __future__ import annotations

import time


class LiteFlowException(Exception):
    """com.yomahub.liteflow.exception.LiteFlowException."""


class LiteflowResponse:
    """com.yomahub.liteflow.flow.LiteflowResponse: success, cause, message, the context beans
    and the executed step string."""

    def __init__(self, chainId=None, success=True, cause=None, message=None, slot=None, stepStr=None):  # noqa: N803
        self.chainId = chainId  # noqa: N815
        self.success = success
        self.cause = cause
        self.message = message
        self.slot = slot
        self.stepStr = stepStr  # noqa: N815

    def isSuccess(self) -> bool:  # noqa: N802
        return self.success

    def getMessage(self) -> str | None:  # noqa: N802
        return self.message

    def getCause(self):  # noqa: N802
        return self.cause

    def getContextBean(self, klass):  # noqa: N802
        if self.slot is None:
            return None
        return self.slot.contextBeanMap.get(klass.__name__)

    def getExecuteStepStrWithTime(self) -> str | None:  # noqa: N802
        return self.stepStr


class Slot:
    """com.yomahub.liteflow.slot.Slot: the chain's request id and the context beans of the run,
    bound the way DataBus.offerSlotByBean does — the key is the lower-first simple class name
    unless the bean carries @ContextBean."""

    def __init__(self, chainId: str, requestId: str, contextBeanArray: tuple) -> None:  # noqa: N803
        self.chainId = chainId  # noqa: N815
        self.requestId = requestId  # noqa: N815
        self.contextBeanMap: dict = {}
        self.bindingMap: dict = {}  # the keys bindParam hands the script: the lower-first names
        for bean in contextBeanArray:
            name = type(bean).__name__
            self.contextBeanMap[name] = bean
            self.bindingMap[name[:1].lower() + name[1:]] = bean
        self.steps: list = []

    def addStep(self, step: str) -> None:
        self.steps.append(step)


class ScriptExecuteWrap:
    """com.yomahub.liteflow.script.ScriptExecuteWrap, the fields the script SPI reads: the chain
    and node ids, and the node's script text and the bound msgContext."""

    def __init__(self, currChainId=None, nodeId=None, script=None, msgContext=None) -> None:  # noqa: N803
        self.currChainId = currChainId  # noqa: N815
        self.nodeId = nodeId  # noqa: N815
        self.script = script
        self.msgContext = msgContext  # noqa: N815


class FlowExecutor:
    """The @Resource FlowExecutor of FlowLogExecutor: one THEN(scriptId) chain per script, the
    node read fresh from iot_script (FlowBus's registry replaced by the row — see the SPI
    executor's docstring)."""

    def __init__(self) -> None:
        from fastbee.web import container

        self.scriptExecutor = container.bean("com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor").init()  # noqa: N815
        self.scriptService = container.bean("com.fastbee.iot.service.IScriptService")  # noqa: N815

    # LiteFlowChainELBuilder.createChain().setChainName(eChainName).setEL(el).build():
    # the EL is always THEN(scriptId), so the build only proves the node exists
    def buildChain(self, chainName: str, el: str) -> None:  # noqa: N802, A002
        node_id = el.removeprefix("THEN(").removesuffix(")")
        if self._node(node_id) is None:
            raise LiteFlowException(f"chain[{chainName}] references the missing node[{node_id}]")

    def execute2RespWithRid(self, chainId: str, param, requestId: str, *contextBeanArray) -> LiteflowResponse:  # noqa: N802, A002
        from fastbee.app.ruleEngine.context.msg_context import LFLoggerManager

        node_id = chainId.removeprefix("dataChain_")
        node = self._node(node_id)
        slot = Slot(chainId, requestId, contextBeanArray)
        LFLoggerManager.setRequestId(requestId)
        started = time.monotonic()
        cause = None
        try:
            msgContext = slot.bindingMap.get("msgContext")  # noqa: N806
            wrap = ScriptExecuteWrap(
                currChainId=chainId,
                nodeId=node_id,
                script=None if node is None else node.scriptData,
                msgContext=msgContext,
            )
            self.scriptExecutor.executeScript(wrap)
        except Exception as error:  # the chain's failure, what the slot stores
            cause = error
        finally:
            LFLoggerManager.setRequestId("")
        elapsed = int((time.monotonic() - started) * 1000)
        if cause is not None:
            return LiteflowResponse(
                chainId=chainId, success=False, cause=cause, message=_message_of(cause), slot=slot
            )
        name = None if node is None else node.scriptName
        step = f"{node_id}[{name if name is not None else 'null'}]<{elapsed}>"
        return LiteflowResponse(chainId=chainId, success=True, slot=slot, stepStr=step)

    def _node(self, nodeId: str):  # noqa: A002
        """FlowBus.getNode: the iot_script row of the node id."""
        return self.scriptService.selectRuleScriptById(nodeId)


def _message_of(cause: Exception) -> str:
    """Exception.getMessage(): a ported JavaError carries its message, any other the str."""
    message = getattr(cause, "message", None)
    return str(cause) if message is None else str(message)
