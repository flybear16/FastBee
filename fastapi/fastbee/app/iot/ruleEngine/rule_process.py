"""com.fastbee.iot.ruleEngine.RuleProcess (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/ruleEngine/RuleProcess.java):
执行规则引擎 — the data-flow scripts of iot_script (purpose 1, the event, enabled) run in
script_order over the message; each builds its dataChain_<id> chain and runs under the sandbox,
the context a script leaves standing even when a later one fails.  The device's product is
cached under device:msg:<sn> (getDeviceDetail, the pre-ACL entries re-queried by userId).
LiteFlow runs the scripts as Groovy in Java; here they are Python through the same shape."""

from __future__ import annotations

import logging

from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.iot.model.product_code import ProductCode
from fastbee.app.iot.model.script_condition import ScriptCondition
from fastbee.app.ruleEngine.context.msg_context import MsgContext
from fastbee.web import container

log = logging.getLogger("fastbee.iot.ruleEngine.RuleProcess")


class RuleProcess:
    def __init__(self) -> None:
        self.flowLogExecutor = container.bean("com.fastbee.ruleEngine.core.FlowLogExecutor")  # noqa: N815
        self.scriptService = container.bean("com.fastbee.iot.service.IScriptService")  # noqa: N815
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # noqa: N815
        self.productService = container.bean("com.fastbee.iot.service.IProductService")  # noqa: N815
        self.scriptSandbox = container.bean("com.fastbee.ruleEngine.security.ScriptSandbox")  # noqa: N815

    def processRuleScript(self, serialNumber: str, event: int, topic: str, payload: str) -> MsgContext:  # noqa: N802, A002
        # System.out.println("执行产品规则脚本...")
        print("执行产品规则脚本...")
        productCode = self.getDeviceDetail(serialNumber)  # noqa: N806
        if productCode is None:
            return MsgContext()
        # 查询数据流脚本组件
        scriptCondition = ScriptCondition()  # noqa: N806
        scriptCondition.productId = productCode.productId
        scriptCondition.scriptEvent = event  # 事件 1=设备上报 2=平台下发 3=设备上线 4=设备下线
        scriptCondition.scriptPurpose = 1  # 脚本用途：数据流=1
        scriptCondition.enable = 1
        scriptIds = self.scriptService.selectRuleScriptIdArray(scriptCondition)  # noqa: N806
        context = (
            MsgContext.builder()
            .serialNumber(serialNumber)
            .productId(productCode.productId)
            .protocolCode(productCode.protocolCode)
            .payload(payload)
            .topic(topic)
            .build()
        )
        # 如果查询不到脚本，则认为是不用处理
        if scriptIds is None or len(scriptIds) == 0:
            return MsgContext()
        # 动态构造Chain和EL表达式
        for script in scriptIds:
            eChainName = "dataChain_" + script  # noqa: N806
            requestId = "script/" + script
            el = "THEN(" + script + ")"
            self.flowLogExecutor.flowExecutor.buildChain(eChainName, el)
            # 执行规则脚本（脚本内容来自数据库，等同于不可信代码，必须在沙箱内执行）
            response = self.scriptSandbox.call(
                lambda: self.flowLogExecutor.execute2RespWithRid(eChainName, None, requestId, context)
            )
            if not response.isSuccess():
                log.error("规则脚本执行发生错误：%s", response.getMessage())
        return context

    def getDeviceDetail(self, serialNumber: str) -> ProductCode | None:  # noqa: N802, A002
        """查询产品id,协议编号，缓存到redis,后续查询协议的地方替换数据库查询"""
        import fastbee.fastjson as fastjson

        cacheKey = RedisKeyBuilder.buildDeviceMsgCacheKey(serialNumber)  # noqa: N806
        if self.redisCache.containsKey(cacheKey):
            cacheObject = self.redisCache.getCacheObject(cacheKey)
            productCode = None if cacheObject is None else fastjson.loads(_to_string(cacheObject), ProductCode)
            # Upgrade pre-ACL cache entries instead of denying legitimate device owners.
            if productCode is not None and productCode.userId is not None:
                return productCode
        productCode = self.productService.getProtocolBySerialNumber(serialNumber)  # noqa: N806
        if productCode is not None:
            self.redisCache.setCacheObject(cacheKey, fastjson.dumps(productCode, class_names=False))
        return productCode


def _to_string(cacheObject) -> str:
    """cacheObject.toString(): the JSON text the cache stores."""
    return cacheObject if isinstance(cacheObject, str) else str(cacheObject)
