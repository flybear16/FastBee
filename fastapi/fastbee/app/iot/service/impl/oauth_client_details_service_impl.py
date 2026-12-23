"""com.fastbee.iot.service.impl.OauthClientDetailsServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/OauthClientDetailsServiceImpl.java):
the cloud-to-cloud clients, a plain CRUD over the mapper."""

from __future__ import annotations

from typing import Any

from fastbee.web import container


class OauthClientDetailsServiceImpl:
    def __init__(self) -> None:
        self.oauthClientDetailsMapper = container.bean("com.fastbee.iot.mapper.OauthClientDetailsMapper")

    def selectOauthClientDetailsByClientId(self, clientId: str | None) -> Any:  # noqa: N802
        return self.oauthClientDetailsMapper.selectOauthClientDetailsByClientId(clientId)

    def selectOauthClientDetailsList(self, oauthClientDetails: Any) -> list:
        return self.oauthClientDetailsMapper.selectOauthClientDetailsList(oauthClientDetails)

    def insertOauthClientDetails(self, oauthClientDetails: Any) -> int:
        return self.oauthClientDetailsMapper.insertOauthClientDetails(oauthClientDetails)

    def updateOauthClientDetails(self, oauthClientDetails: Any) -> int:
        return self.oauthClientDetailsMapper.updateOauthClientDetails(oauthClientDetails)

    def deleteOauthClientDetailsByClientIds(self, clientIds: list) -> int:  # noqa: N802
        return self.oauthClientDetailsMapper.deleteOauthClientDetailsByClientIds(clientIds)

    def deleteOauthClientDetailsByClientId(self, clientId: str | None) -> int:  # noqa: N802
        return self.oauthClientDetailsMapper.deleteOauthClientDetailsByClientId(clientId)
