"""com.fastbee.iot.service.impl.ProtocolServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ProtocolServiceImpl.java):
the protocols, a plain CRUD over the mapper."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils
from fastbee.web import container


class ProtocolServiceImpl:
    def __init__(self) -> None:
        self.protocolMapper = container.bean("com.fastbee.iot.mapper.ProtocolMapper")

    def selectProtocolById(self, id: int | None) -> Any:  # noqa: A002, N802
        return self.protocolMapper.selectProtocolById(id)

    def selectProtocolList(self, protocol: Any) -> list:
        return self.protocolMapper.selectProtocolList(protocol)

    def insertProtocol(self, protocol: Any) -> int:
        protocol.createTime = date_utils.getNowDate()
        if protocol.protocolStatus is None:
            protocol.protocolStatus = 1
        return self.protocolMapper.insertProtocol(protocol)

    def updateProtocol(self, protocol: Any) -> int:
        protocol.updateTime = date_utils.getNowDate()
        return self.protocolMapper.updateProtocol(protocol)

    def deleteProtocolByIds(self, ids: list) -> int:  # noqa: N802
        return self.protocolMapper.deleteProtocolByIds(ids)

    def deleteProtocolById(self, id: int | None) -> int:  # noqa: A002, N802
        return self.protocolMapper.deleteProtocolById(id)

    def selectAll(self) -> list:  # noqa: N802
        return self.protocolMapper.selectAll(1, 0)

    def selectByCondition(self, protocol: Any) -> list:
        return self.protocolMapper.selectByUnion(protocol)
