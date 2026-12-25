"""com.fastbee.sip.handler.req.message.notify.cmdType.KeepaliveHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/notify/cmdType/KeepaliveHandler.java):
the heartbeat of a device — for a sip_device row with the body's DeviceID the address the Via
names (the sent-by pair when the stack filled neither rport nor received), the last connect
time, updateSipDeviceStatus, a catalog query on every heartbeat and the 200; a body whose
DeviceID has no row gets no answer at all."""

from __future__ import annotations

import logging

from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.sip.handler.req.message.i_message_handler import IMessageHandler
from fastbee.app.sip.handler.req.req_abstract_handler import (
    ReqAbstractHandler,
    is_xml_error,
    print_stack_trace,
)
from fastbee.app.sip.server.jain_sip import InvalidArgumentException, ParseException, SipException
from fastbee.app.sip.util.xml_util import getText
from fastbee.web import container
from fastbee.web.errors import JavaError

log = logging.getLogger("com.fastbee.sip.handler.req.message.notify.cmdType.KeepaliveHandler")


class KeepaliveHandler(ReqAbstractHandler, IMessageHandler):
    def __init__(self, notifyMessageHandler) -> None:  # @Autowired NotifyMessageHandler
        super().__init__()
        self.notifyMessageHandler = notifyMessageHandler  # noqa: N815
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N815
        self.messageInvoker = container.bean("com.fastbee.sip.server.MessageInvoker")  # noqa: N815
        self.mqttService = container.bean("com.fastbee.sip.service.IMqttService")  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.notifyMessageHandler.addHandler("Keepalive", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        try:
            rootElement = self.getRootElement(evt)
            deviceId = getText(rootElement, "DeviceID")  # noqa: N815
            if self.sipDeviceService.exists(deviceId):
                viaHeader = evt.getRequest().getHeader("Via")  # noqa: N815
                received = viaHeader.getReceived()  # noqa: N815
                rPort = viaHeader.getRPort()  # noqa: N815
                if string_utils.isEmpty(received) or rPort == -1:
                    log.warning(  # noqa: N815
                        "本地地址替代! received:%s,rPort:%s [%s:%s]",
                        received,
                        rPort,
                        viaHeader.getHost(),
                        viaHeader.getPort(),
                    )
                    received = viaHeader.getHost()  # noqa: N815
                    rPort = viaHeader.getPort()  # noqa: N815
                device.lastConnectTime = date_utils.getNowDate()
                device.ip = received
                device.port = rPort
                device.hostAddress = received + ":" + str(rPort)
                log.info("设备:%s 心跳上报时间:%s", deviceId, _date_text(device.lastConnectTime))
                self.sipDeviceService.updateSipDeviceStatus(device)
                self.messageInvoker.catalogQuery(device)
                self.responseAck(evt)
        except (ParseException, SipException, InvalidArgumentException) as e:
            print_stack_trace(e)  # e.printStackTrace()
        except JavaError as e:  # DocumentException | SAXException
            if not is_xml_error(e):
                raise
            print_stack_trace(e)


_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _date_text(value) -> str:
    """What {} writes for a java.util.Date: 'Thu Dec 25 16:30:01 CST 2026'."""
    return (
        f"{_WEEKDAYS[value.weekday()]} {_MONTHS[value.month - 1]} {value.day:02d}"
        f" {value:%H:%M:%S} CST {value.year}"
    )


__all__ = ["KeepaliveHandler"]
