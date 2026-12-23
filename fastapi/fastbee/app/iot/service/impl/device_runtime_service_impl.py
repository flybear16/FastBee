"""com.fastbee.iot.service.impl.DeviceRuntimeServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/DeviceRuntimeServiceImpl.java):
设备实时运行状态: the cached models of a product against the values a device reported last."""

from __future__ import annotations

import datetime as dt

import fastbee.fastjson as fastjson
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.common.enums.function_reply_status import FunctionReplyStatus
from fastbee.app.common.enums.things_model_type import ThingsModelType
from fastbee.app.common.utils.date_utils import getNowDate, getTimestamp
from fastbee.app.iot.domain.device_log import DeviceLog
from fastbee.app.iot.domain.function_log import FunctionLog
from fastbee.app.iot.model.specs import Specs
from fastbee.web import container
from fastbee.web.errors import NullPointerException


class DeviceRuntimeServiceImpl:
    def __init__(self) -> None:
        self.redisCache: RedisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.logService = container.bean("com.fastbee.iot.service.IFunctionLogService")
        self.thingsModelService = container.bean("com.fastbee.iot.service.IThingsModelService")

    def runtimeBySerialNumber(  # noqa: N802
        self,
        serialNumber: str | None,
        type: ThingsModelType,  # noqa: A002
        productId: int | None,
        slaveId: int | None,
    ) -> list[DeviceLog]:
        # 获取redis中的物模型
        things_model = self.thingsModelService.getCacheThingsModelByProductId(productId)
        thing_model_object = fastjson.loads(things_model)
        key = "properties" if type == ThingsModelType.PROP else "functions"
        properties = fastjson.get_string(thing_model_object, key)
        # 在redis中查找实时数据
        cache_key = RedisKeyBuilder.buildDeviceRtCacheKey(serialNumber)
        # 物模型标识符 -- value
        cache_map = self.redisCache.getCacheMap(cache_key)
        # 查询是否有计算公式参数
        params_key = RedisKeyBuilder.buildDeviceRtParamsKey(serialNumber)
        self.redisCache.getCacheMap(params_key)
        results: list[DeviceLog] = []
        prop_list = fastjson.parse_array(properties, Specs)
        for specs in prop_list:
            if _equals(specs.slaveId, slaveId):
                log = DeviceLog()
                log.modelName = specs.name
                log.logType = type.code
                log.specs = fastjson.dumps(specs.datatype)
                log.identify = specs.id
                log.serialNumber = serialNumber
                log.slaveId = specs.slaveId
                log.isMonitor = specs.isMonitor
                log.formula = specs.formula
                if cache_map and specs.id in cache_map:
                    value_log = fastjson.loads(fastjson.loads(cache_map[specs.id]).toString(), DeviceLog)
                    log.logValue = value_log.logValue
                    log.updateTime = value_log.ts
                    log.ts = value_log.ts
                results.append(log)
        result = [log for log in results if _int(log.logType) == type.code]
        for log in result:
            parseSpecs(log)
        return result

    def runtimeReply(self, serialNumber: str | None) -> list[FunctionLog]:  # noqa: N802
        """根据设备编号查询设备服务调用日志情况"""
        log = FunctionLog()
        log.serialNumber = serialNumber
        log.funType = 1  # 1-服务下发
        log_list = self.logService.selectFunctionLogList(log)
        for item in log_list:
            if item.replyTime is None:
                item.replyTime = getNowDate()
            item.showValue = item.resultMsg
            # 设备超过10s未回复，则认为下发失败
            if (
                _int(item.resultCode) == FunctionReplyStatus.NORELY.code
                and getTimestamp() - _millis(item.createTime) > 10000
            ):
                item.showValue = FunctionReplyStatus.FAIl.message
                item.resultCode = FunctionReplyStatus.FAIl.code
        return log_list


def parseSpecs(log: DeviceLog) -> None:
    """The specs text as a DeviceLog.DataType, or an integer one when there is none."""
    data_type = DeviceLog.DataType()
    if log.specs is not None and log.specs != "null":
        log.dataType = fastjson.loads(fastjson.loads(log.specs).toString(), DeviceLog.DataType)
    else:
        data_type.type = "integer"
        log.dataType = data_type


def _equals(left: int | None, right: int | None) -> bool:
    if left is None:  # getSlaveId() is asked of nothing
        raise NullPointerException(None)
    return left == right


def _int(value: int | None) -> int:
    if value is None:  # unboxed
        raise NullPointerException(None)
    return value


def _millis(moment: dt.datetime | None) -> int:
    if moment is None:  # getTime() is asked of nothing
        raise NullPointerException(None)
    from fastbee.app.common.utils.date_utils import _JVM_ZONE

    return int(moment.replace(tzinfo=_JVM_ZONE).timestamp() * 1000)
