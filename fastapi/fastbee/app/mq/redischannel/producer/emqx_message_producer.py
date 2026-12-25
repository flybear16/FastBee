"""com.fastbee.mq.redischannel.producer.EmqxMessageProducer (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/redischannel/producer/EmqxMessageProducer.java):
the IEmqxMessageProducer of the platform client's callback: straight into the uplink queue."""

from __future__ import annotations


class EmqxMessageProducer:
    def sendEmqxMessage(self, topicName, deviceReportBo) -> None:  # noqa: N802, A002
        from fastbee.app.mq.redischannel.producer.message_producer import MessageProducer

        MessageProducer.sendOtherMsg(deviceReportBo)
