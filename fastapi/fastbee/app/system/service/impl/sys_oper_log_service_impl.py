"""com.fastbee.system.service.impl.SysOperLogServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysOperLogServiceImpl.java)."""

from __future__ import annotations

from typing import Any

from fastbee.web import container


class SysOperLogServiceImpl:
    def __init__(self) -> None:
        self.operLogMapper = container.bean("com.fastbee.system.mapper.SysOperLogMapper")

    def insertOperlog(self, operLog: Any) -> None:
        self.operLogMapper.insertOperlog(operLog)

    def selectOperLogList(self, operLog: Any) -> list:
        return self.operLogMapper.selectOperLogList(operLog)

    def deleteOperLogByIds(self, operIds: list) -> int:
        return self.operLogMapper.deleteOperLogByIds(operIds)

    def selectOperLogById(self, operId: int) -> Any:
        return self.operLogMapper.selectOperLogById(operId)

    def cleanOperLog(self) -> None:
        self.operLogMapper.cleanOperLog()
