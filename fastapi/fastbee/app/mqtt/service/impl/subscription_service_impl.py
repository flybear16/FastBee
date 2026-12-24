"""com.fastbee.mqtt.service.impl.SubscriptionServiceImpl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/service/impl/SubscriptionServiceImpl.java):
订阅缓存.  No Java code calls the service (the broker keeps subscriptions in ClientManager's
maps), so subscribe/unsubscribe stay what they are: a Redis list write and a Redis hash delete."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.SubscriptionServiceImpl")


class SubscriptionServiceImpl:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    # /** 保存客户订阅的主题 */
    def subscribe(self, subscribeList: list, clientId: str) -> None:  # noqa: N802, A002
        self.redisCache.setCacheList(clientId, subscribeList)

    # /** 解除订阅 */
    def unsubscribe(self, clientId: str, topicName: str) -> None:  # noqa: N802
        self.redisCache.delHashValue(topicName, clientId)

    # /** 获取订阅了 topic 的客户id */
    def searchSubscribeClientList(self, topic: str) -> None:  # noqa: N802
        return None
