"""com.fastbee.iot.service.impl.FunctionLogServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/FunctionLogServiceImpl.java):
设备服务下发日志, the function calls sent to devices."""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.function_log import FunctionLog
from fastbee.web import container
from fastbee.web.errors import JavaError
from fastbee.web.jackson_reader import _sdf_parse, _SdfError
from fastbee.web.text import java_str


class FunctionLogServiceImpl:
    def __init__(self) -> None:
        self.functionLogMapper = container.bean("com.fastbee.iot.mapper.FunctionLogMapper")

    def selectFunctionLogById(self, id: int | None) -> Any:  # noqa: A002, N802
        return self.functionLogMapper.selectFunctionLogById(id)

    def selectFunctionLogList(self, functionLog: FunctionLog) -> list:  # noqa: N802
        return self.functionLogMapper.selectFunctionLogList(functionLog)

    def insertFunctionLog(self, functionLog: FunctionLog) -> int:  # noqa: N802
        functionLog.createTime = date_utils.getNowDate()
        return self.functionLogMapper.insertFunctionLog(functionLog)

    def insertBatch(self, list: list) -> None:  # noqa: A002  # 批量插入数据
        self.functionLogMapper.insertBatch(list)

    def updateFunctionLog(self, functionLog: FunctionLog) -> int:  # noqa: N802
        return self.functionLogMapper.updateFunctionLog(functionLog)

    def deleteFunctionLogByIds(self, ids: list) -> int:  # noqa: N802
        return self.functionLogMapper.deleteFunctionLogByIds(ids)

    def deleteFunctionLogById(self, id: int | None) -> int:  # noqa: A002, N802
        return self.functionLogMapper.deleteFunctionLogById(id)

    def deleteFunctionLogByDeviceNumber(self, serialNumber: str | None) -> int:  # noqa: N802
        return self.functionLogMapper.deleteFunctionLogBySerialNumber(serialNumber)

    def updateFuncLogBatch(self, log: FunctionLog) -> None:  # noqa: N802  # 批量更新日志状态值
        self.functionLogMapper.updateFuncLogBatch(log)

    def updateByMessageId(self, log: FunctionLog) -> None:  # noqa: N802
        self.functionLogMapper.updateByMessageId(log)

    def listHistory(self, functionLogVO: Any) -> list:
        return self.functionLogMapper.listHistory(functionLogVO)

    def countThingsModelInvoke(self, dataCenterParam: Any) -> list:  # noqa: N802
        beginTime = None
        endTime = None
        # getBeginTime() != "" compares references, and the bound String is never the literal
        if dataCenterParam.beginTime is not None and dataCenterParam.endTime is not None:
            beginTime = self.parseTime(dataCenterParam.beginTime)
            endTime = self.parseTime(dataCenterParam.endTime)
        return self.functionLogMapper.countThingsModelInvoke(dataCenterParam, beginTime, endTime)

    def parseTime(self, time: str) -> dt.datetime:  # noqa: N802
        try:
            return _sdf_parse(time, "yyyy-MM-dd HH:mm:ss")  # new SimpleDateFormat(pattern).parse
        except _SdfError as error:
            raise JavaError(
                "时间格式错误: " + java_str(time), "java.lang.IllegalArgumentException"
            ) from error
