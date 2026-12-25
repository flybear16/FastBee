"""com.fastbee.mq.redischannel.consumer.DeviceOtherMsgConsumer (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/redischannel/consumer/DeviceOtherMsgConsumer.java):
the consumer the listener hands a message to."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.DeviceOtherMsgConsumer")


class DeviceOtherMsgConsumer:
    def __init__(self) -> None:
        self.otherMsgHandler = container.bean("com.fastbee.mq.service.impl.DeviceOtherMsgHandler")  # noqa: N815

    def consume(self, bo) -> None:
        try:
            # 处理emq订阅的非 property/post 属性上报的消息 ，因为其他消息量小，放在一起处理
            self.otherMsgHandler.messageHandler(bo)
        except Exception as e:  # noqa: BLE001
            log.error("=>设备其他消息处理出错", exc_info=e)
