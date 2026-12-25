"""com.fastbee.gateway.boot.start.subscribeCallback (springboot/fastbee-gateway/gateway-boot/src/main/java/com/fastbee/gateway/boot/start/subscribeCallback.java):
the IMqttMessageListener of the platform's own client.  Only messages of the EMQX-mode
subscriptions land here — the embedded broker mode subscribes nothing — and the message goes to
the uplink queue, the way the EMQX deployment does it."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.subscribeCallback")


class subscribeCallback:
    def __init__(self) -> None:
        try:
            self.ruleProcess = container.bean("com.fastbee.iot.ruleEngine.RuleProcess")
        except KeyError:
            # RuleProcess is the script engine of unit R3: until then the seam answers null
            self.ruleProcess = None
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")  # noqa: N815
        self.emqxMessageSerice = container.bean("com.fastbee.mqttclient.IEmqxMessageProducer")  # noqa: N815

    def messageArrived(self, topic: str, mqtt_message) -> None:  # noqa: N802, A002
        message = mqtt_message.payload.decode("utf-8", "replace")  # new String(mqttMessage.getPayload())
        log.info("接收消息主题 : " + topic)
        log.info("接收消息Qos : " + str(mqtt_message.qos))
        log.info("接收消息内容 : " + message)

        # 这里默认设备编号长度超过9位
        split = topic.split("/")
        sn = next(imei for imei in split if len(imei) > 9)  # .findFirst().get()
        # 规则引擎脚本处理,完成后返回结果 — the Python script engine is unit R3: the seam answers
        # null and the topic and message stand, the same seam the broker's uplink uses
        from fastbee.app.mqtt.handler.mqtt_publish import _process_rule_script

        context = _process_rule_script(self.ruleProcess, sn, 1, topic, message)
        if context is not None and _is_not_empty(context.get("payload")) and _is_not_empty(context.get("topic")):
            topic = context.get("topic")
            message = context.get("payload")
        serialNumber = self.topicsUtils.parseSerialNumber(topic)  # noqa: N806
        productId = self.topicsUtils.parseProductId(topic)  # noqa: N806
        name = self.topicsUtils.parseTopicName(topic)
        from fastbee.app.common.core.mq.device_report_bo import DeviceReportBo
        from fastbee.app.common.enums.server_type import ServerType
        from fastbee.app.common.utils.date_utils import getNowDate

        reportBo = DeviceReportBo(  # noqa: N806
            serialNumber=serialNumber,
            productId=productId,
            data=message.encode("utf-8"),
            platformDate=getNowDate(),
            topicName=topic,
            serverType=ServerType.MQTT,
        )
        # /*将mqtt的消息发送至MQ队列处理消息 ,减轻mqtt客户端消息压力*/
        self.emqxMessageSerice.sendEmqxMessage(name, reportBo)


def _is_not_empty(value) -> bool:
    from fastbee.app.common.utils.string_utils import isNotEmpty

    return isNotEmpty(value)
