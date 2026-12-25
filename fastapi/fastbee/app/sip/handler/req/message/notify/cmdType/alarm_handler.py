"""com.fastbee.sip.handler.req.message.notify.cmdType.AlarmHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/notify/cmdType/AlarmHandler.java):
an alarm a device notifies: the body read as an Alarm and published as the device's event
(mqttService.publishEvent); no answer goes back to the device."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler
from fastbee.app.sip.server.msg.alarm import Alarm
from fastbee.web import container

log = logging.getLogger("com.fastbee.sip.handler.req.message.notify.cmdType.AlarmHandler")


class AlarmHandler(IMessageHandler):
    def __init__(self, notifyMessageHandler) -> None:  # @Autowired NotifyMessageHandler
        self.notifyMessageHandler = notifyMessageHandler  # noqa: N815
        self.messageInvoker = container.bean("com.fastbee.sip.server.MessageInvoker")  # noqa: N815
        self.mqttService = container.bean("com.fastbee.sip.service.IMqttService")  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.notifyMessageHandler.addHandler("Alarm", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        log.info("设备报警：%s", device.deviceId)
        message = self.messageInvoker.messageToObj(evt)
        if isinstance(message, Alarm):
            log.info("报警内容：%s", message)
            self.mqttService.publishEvent(message)


__all__ = ["AlarmHandler"]
