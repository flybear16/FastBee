"""com.fastbee.system.service.impl.SysLogininforServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysLogininforServiceImpl.java):
the login log, straight through to its mapper."""

from __future__ import annotations

from typing import Any

from fastbee.web import container


class SysLogininforServiceImpl:
    def __init__(self) -> None:
        self.logininforMapper = container.bean("com.fastbee.system.mapper.SysLogininforMapper")

    def insertLogininfor(self, logininfor: Any) -> None:
        self.logininforMapper.insertLogininfor(logininfor)

    def selectLogininforList(self, logininfor: Any) -> list:
        return self.logininforMapper.selectLogininforList(logininfor)

    def deleteLogininforByIds(self, infoIds: list) -> int:
        return self.logininforMapper.deleteLogininforByIds(infoIds)

    def cleanLogininfor(self) -> None:
        self.logininforMapper.cleanLogininfor()
