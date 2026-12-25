"""com.fastbee.sip.handler.req.message.response.cmdType.DeviceInfoHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/cmdType/DeviceInfoHandler.java):
the DeviceInfo answer of a device: name, manufacturer, model and firmware onto the sip_device
row (updateDevice), the stream mode UDP while unset, the device's info published
(mqttService.publishInfo), and the 200."""

from __future__ import annotations

import logging

from fastbee.app.common.utils import string_utils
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

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.cmdType.DeviceInfoHandler")


class DeviceInfoHandler(ReqAbstractHandler, IMessageHandler):
    def __init__(self, responseMessageHandler) -> None:  # @Autowired ResponseMessageHandler
        super().__init__()
        self.responseMessageHandler = responseMessageHandler  # noqa: N815
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N815
        self.mqttService = container.bean("com.fastbee.sip.service.IMqttService")  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.responseMessageHandler.addHandler("DeviceInfo", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        try:
            rootElement = self.getRootElement(evt)
            device.deviceName = getText(rootElement, "DeviceName")
            device.manufacturer = getText(rootElement, "Manufacturer")
            device.model = getText(rootElement, "Model")
            device.firmware = getText(rootElement, "Firmware")
            if string_utils.isEmpty(device.streamMode):
                device.streamMode = "UDP"
            self.sipDeviceService.updateDevice(device)
            self.mqttService.publishInfo(device)
            self.responseAck(evt)
        except (ParseException, SipException, InvalidArgumentException) as e:
            print_stack_trace(e)  # e.printStackTrace()
        except JavaError as e:  # DocumentException | SAXException
            if not is_xml_error(e):
                raise
            print_stack_trace(e)


__all__ = ["DeviceInfoHandler"]
