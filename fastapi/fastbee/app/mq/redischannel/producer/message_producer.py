"""com.fastbee.mq.redischannel.producer.MessageProducer (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/redischannel/producer/MessageProducer.java):
设备消息生产者 ,设备的消息发送通道."""

from __future__ import annotations


class MessageProducer:
    @staticmethod
    def sendOtherMsg(bo) -> None:  # noqa: N802
        from fastbee.app.mq.redischannel.queue.device_other_queue import DeviceOtherQueue

        DeviceOtherQueue.offer(bo)
