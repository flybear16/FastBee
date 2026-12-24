"""com.fastbee.common.utils.gateway.mq.TopicsUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/gateway/mq/TopicsUtils.java):
the topic builder the publish paths read.  Only buildTopic has callers so far; the parse and
validate members are the runtime unit's."""

from __future__ import annotations

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.web.text import java_str


class TopicsUtils:
    enabled = True  # @Value on the configuration: the default the bean field holds

    def buildTopic(self, productId: int | None, serialNumber: str | None, type) -> str:  # noqa: A002
        """订阅属性: 如果启动emq 则为 /+/+/property/post, 如果启动netty的mqttBroker 则为
        /{productId}/{serialNumber}/property/post.  发布都为：/{productId}/{serialNumber}/property/get"""
        product = java_str(productId)
        if productId is None or productId == -1 or productId == 0:
            product = "+"
        if serialNumber is None or serialNumber == "":
            serialNumber = "+"
        if type.type == 0:
            return (
                "/" + product + "/" + serialNumber + type.topicSuffix
                if self.enabled
                else FastBeeConstant.MQTT.PREDIX + type.topicSuffix
            )
        return "/" + product + "/" + serialNumber + type.topicSuffix
