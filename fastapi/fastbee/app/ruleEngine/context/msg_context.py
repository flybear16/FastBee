"""com.fastbee.ruleEngine.context.MsgContext (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/context/MsgContext.java):
the one context object a data-flow script is bound under (``msgContext``, the lower-first simple
name LiteFlow's DataBus binds a context bean by).  The script mutates topic/payload in place; a
failing script leaves what it already set.  The Lombok surface is mirrored exactly: a builder-built
context has a null dataMap (the log lines of the oracle show ``dataMap=null``), a no-args one an
empty map, and setData on null values throws."""

from __future__ import annotations

import logging
import threading


class _RequestContext(threading.local):
    request_id: str = ""


class LFLoggerManager:
    """com.yomahub.liteflow.log.LFLoggerManager: the request id of the executing chain, a
    thread-local the FlowExecutor sets before the script runs and printlog prefixes."""

    @staticmethod
    def setRequestId(request_id: str) -> None:  # noqa: N802
        _REQUEST.request_id = request_id or ""

    @staticmethod
    def getRequestId() -> str:  # noqa: N802
        return _REQUEST.request_id


_REQUEST = _RequestContext()


def _format(message: str, args: tuple) -> str:
    """SLF4J's {} placeholders, what ScriptLog hands the logger."""
    for arg in args:
        message = message.replace("{}", str(arg), 1)
    return message


class NullParamException(Exception):
    """com.yomahub.liteflow.exception.NullParamException."""


class MsgContext:
    __java_name__ = "com.fastbee.ruleEngine.context.MsgContext"

    logger = logging.getLogger("script")

    def __init__(self) -> None:
        # 消息主题
        self.topic: str | None = None  # noqa: N815
        # 消息内容
        self.payload: str | None = None  # noqa: N815
        # 设备编号
        self.serialNumber: str | None = None  # noqa: N815
        # 产品id
        self.productId: int | None = None  # noqa: N815
        # 协议编码
        self.protocolCode: str | None = None  # noqa: N815
        # the field initializer runs in the no-args constructor; @Builder hands the all-args one
        # null for every unset field, which is why the engine's contexts log dataMap=null
        self.dataMap: dict | None = {}  # noqa: N815

    # ---------------------------------------------------------------- Lombok's builders

    @classmethod
    def builder(cls) -> "MsgContextBuilder":
        return MsgContextBuilder()

    @classmethod
    def of(cls, topic, payload, serialNumber, productId, protocolCode, dataMap) -> "MsgContext":  # noqa: N802, N803
        """The @AllArgsConstructor: every field assigned, no initializer runs."""
        context = cls.__new__(cls)
        context.topic = topic
        context.payload = payload
        context.serialNumber = serialNumber
        context.productId = productId
        context.protocolCode = protocolCode
        context.dataMap = dataMap
        return context

    # ---------------------------------------------------------------- the Java getters/setters

    def getTopic(self) -> str | None:  # noqa: N802
        return self.topic

    def setTopic(self, topic: str | None) -> None:  # noqa: N802
        self.topic = topic

    def getPayload(self) -> str | None:  # noqa: N802
        return self.payload

    def setPayload(self, payload: str | None) -> None:  # noqa: N802
        self.payload = payload

    def getSerialNumber(self) -> str | None:  # noqa: N802
        return self.serialNumber

    def setSerialNumber(self, serialNumber: str | None) -> None:  # noqa: N802, A003
        self.serialNumber = serialNumber

    def getProductId(self) -> int | None:  # noqa: N802
        return self.productId

    def setProductId(self, productId: int | None) -> None:  # noqa: N802, A003
        self.productId = productId

    def getProtocolCode(self) -> str | None:  # noqa: N802
        return self.protocolCode

    def setProtocolCode(self, protocolCode: str | None) -> None:  # noqa: N802, A003
        self.protocolCode = protocolCode

    def getDataMap(self) -> dict | None:  # noqa: N802
        return self.dataMap

    def setDataMap(self, dataMap: dict | None) -> None:  # noqa: N802, A003
        self.dataMap = dataMap

    # ---------------------------------------------------------------- the script surface

    def printlog(self, var1: str, *var2) -> None:  # noqa: N802, A002
        request_id = LFLoggerManager.getRequestId()
        prefix = "" if not request_id else f"[{request_id}]:"
        self.logger.info(prefix + _format(var1, var2))

    def putDataMap(self, key: str, t) -> None:  # noqa: N802, A002
        if self.dataMap is None:
            self.dataMap = {}
        if t is None:
            raise NullParamException("data can't accept null param")
        self.dataMap[key] = t

    def hasData(self, key: str) -> bool:  # noqa: N802
        if self.dataMap is None:
            return False
        return key in self.dataMap

    def getData(self, key: str):  # noqa: N802
        if self.dataMap is None:
            return None
        return self.dataMap.get(key)

    def setData(self, key: str, t) -> None:  # noqa: N802, A002
        self.putDataMap(key, t)

    # "{ topic:${topic}, payload:${payload} }";
    # 自定义占位符，可在脚本中使用msgContext.setData("test":1);
    # 然后通过${test}调用，可在输出侧http body和 sql语句中传入该值
    def placeholders(self, str_: str) -> str:  # noqa: A002
        if self.getData("topic") is None:
            self.setData("topic", self.getTopic())
        if self.getData("payload") is None:
            self.setData("payload", self.getPayload())
        if self.getData("serialNumber") is None:
            self.setData("serialNumber", self.getSerialNumber())
        if self.getData("productId") is None:
            self.setData("productId", self.getProductId())
        if self.getData("protocolCode") is None:
            self.setData("protocolCode", self.getProtocolCode())
        out = str_
        for key, value in self.dataMap.items():
            out = out.replace("${" + key + "}", _string(value))
        return out

    def __str__(self) -> str:
        """Lombok @Data toString, the shape the script log's 上下文数值 lines carry."""
        return (
            f"MsgContext(topic={_string(self.topic)}, payload={_string(self.payload)}, "
            f"serialNumber={_string(self.serialNumber)}, productId={_string(self.productId)}, "
            f"protocolCode={_string(self.protocolCode)}, dataMap={_string(self.dataMap)})"
        )


class MsgContextBuilder:
    """Lombok @Builder: the fields it does not set stay null, dataMap included.  The fluent
    methods carry the field names, so the values live in a map."""

    def __init__(self) -> None:
        self._values: dict = {}

    def topic(self, topic: str) -> "MsgContextBuilder":
        self._values["topic"] = topic
        return self

    def payload(self, payload: str) -> "MsgContextBuilder":
        self._values["payload"] = payload
        return self

    def serialNumber(self, serialNumber: str) -> "MsgContextBuilder":  # noqa: A003
        self._values["serialNumber"] = serialNumber
        return self

    def productId(self, productId: int) -> "MsgContextBuilder":  # noqa: A003
        self._values["productId"] = productId
        return self

    def protocolCode(self, protocolCode: str) -> "MsgContextBuilder":  # noqa: A003
        self._values["protocolCode"] = protocolCode
        return self

    def build(self) -> MsgContext:
        return MsgContext.of(
            self._values.get("topic"),
            self._values.get("payload"),
            self._values.get("serialNumber"),
            self._values.get("productId"),
            self._values.get("protocolCode"),
            None,
        )


def _string(value) -> str:
    """String.valueOf: null prints as null."""
    return "null" if value is None else str(value)
