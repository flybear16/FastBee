"""com.fastbee.sip.handler.req.message.response.cmdType.CatalogHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/response/cmdType/CatalogHandler.java):
the Catalog answer of a device: every Item of the DeviceList becomes a channel row
(updateChannel) — the status from the Status text, the type from the channel id (a short id is
a civil code, written with status 1 and no parent), the audio flag from the type code, the
parent from ParentID (the part after the last slash, null when it is the channel itself), the
map point as BigDecimal.valueOf of the parsed double — and the 200 once the list is done.  An
answer without a DeviceList gets no answer; an Item without a DeviceID is skipped with a
warning; a number that does not parse ends the handler (as the NumberFormatException does)."""

from __future__ import annotations

import logging
from decimal import Decimal

from fastbee.app.common.utils import date_utils
from fastbee.app.sip.domain.sip_device_channel import SipDeviceChannel
from fastbee.app.sip.enums.channel_type import ChannelType
from fastbee.app.sip.enums.device_channel_status import DeviceChannelStatus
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
from fastbee.web.jdtoa import java_double
from fastbee.web.text import java_parse_double, java_parse_int, java_parse_long

log = logging.getLogger("com.fastbee.sip.handler.req.message.response.cmdType.CatalogHandler")


class CatalogHandler(ReqAbstractHandler, IMessageHandler):
    def __init__(self, responseMessageHandler) -> None:  # @Autowired ResponseMessageHandler
        super().__init__()
        self.responseMessageHandler = responseMessageHandler  # noqa: N815
        self.sipDeviceChannelService = container.bean("com.fastbee.sip.service.ISipDeviceChannelService")  # noqa: N815
        self.afterPropertiesSet()

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.responseMessageHandler.addHandler("Catalog", self)

    def handlerCmdType(self, evt, device, element) -> None:  # noqa: N802
        try:
            rootElement = self.getRootElement(evt)
            deviceListElement = rootElement.element("DeviceList")  # noqa: N815
            if deviceListElement is None:
                return
            deviceListIterator = deviceListElement.elementIterator()  # noqa: N815
            if deviceListIterator is not None:
                while True:  # while (deviceListIterator.hasNext())
                    itemDevice = next(deviceListIterator, None)  # noqa: N815
                    if itemDevice is None:
                        break
                    if not self._channel(device, itemDevice):
                        continue
                self.responseAck(evt)
        except (ParseException, SipException, InvalidArgumentException) as e:
            print_stack_trace(e)  # e.printStackTrace()
        except JavaError as e:  # DocumentException | SAXException
            if not is_xml_error(e):
                raise
            print_stack_trace(e)

    def _channel(self, device, itemDevice) -> bool:
        """One Item as a channel row; False when the loop goes on to the next one."""
        deviceChannel = SipDeviceChannel()  # noqa: N815
        channelDeviceElement = itemDevice.element("DeviceID")  # noqa: N815
        if channelDeviceElement is None:
            log.warning("缺少 DeviceID")
            return False
        channelId = channelDeviceElement.getTextTrim()  # noqa: N815
        if channelId is None or channelId == "":
            log.warning("缺少 DeviceID")
            return False
        statusElement = itemDevice.element("Status")  # noqa: N815
        if statusElement is not None:
            status = statusElement.getTextTrim().strip()  # noqa: N815
            if status in ("ON", "On", "ONLINE", "OK"):
                deviceChannel.status = DeviceChannelStatus.online.getValue()
            if status in ("OFF", "Off", "OFFLINE"):
                deviceChannel.status = DeviceChannelStatus.offline.getValue()
        else:
            deviceChannel.status = DeviceChannelStatus.offline.getValue()
        channelType = ChannelType.Other  # noqa: N815
        if len(channelId) <= 8:
            channelType = ChannelType.CivilCode
            deviceChannel.hasaudio = 0
        elif len(channelId) == 20:
            code = java_parse_int(channelId[10:13])  # noqa: N815
            if code == 215:
                channelType = ChannelType.BusinessGroup
                deviceChannel.hasaudio = 0
            elif code == 216:
                channelType = ChannelType.VirtualOrganization
                deviceChannel.hasaudio = 0
            elif code in (136, 137, 138):
                deviceChannel.hasaudio = 1
            else:
                deviceChannel.hasaudio = 0
        deviceChannel.deviceSipId = device.deviceSipId
        deviceChannel.channelSipId = channelId
        channdelNameElement = itemDevice.element("Name")  # noqa: N815
        channelName = channdelNameElement.getTextTrim() if channdelNameElement is not None else ""  # noqa: N815
        deviceChannel.channelName = channelName
        civilCode = getText(itemDevice, "CivilCode")  # noqa: N815
        deviceChannel.civilcode = civilCode
        if channelType == ChannelType.CivilCode and civilCode is None:
            deviceChannel.parental = 1
            if len(channelId) > 2:
                deviceChannel.civilcode = channelId[: len(channelId) - 2]
        if channelType == ChannelType.CivilCode:
            deviceChannel.status = 1
            deviceChannel.parental = 1
            self.sipDeviceChannelService.updateChannel(device.deviceSipId, deviceChannel)
            return False  # continue
        parentId = getText(itemDevice, "ParentID")  # noqa: N815
        if parentId is not None:
            if "/" in parentId:
                lastParentId = parentId[parentId.rfind("/") + 1 :]  # noqa: N815
                deviceChannel.parentid = lastParentId
            else:
                deviceChannel.parentid = parentId
            if deviceChannel.parentid == deviceChannel.channelSipId:
                deviceChannel.parentid = None
        parental = getText(itemDevice, "Parental")  # noqa: N815
        if parental is not None and parental != "" and len(parental) == 1 and java_parse_int(parental) == 0:
            deviceChannel.parental = 0
        else:
            deviceChannel.parental = 1
        if deviceChannel.registerTime is None:
            deviceChannel.registerTime = date_utils.getNowDate()
        deviceChannel.manufacture = getText(itemDevice, "Manufacturer")
        deviceChannel.model = getText(itemDevice, "Model")
        deviceChannel.owner = getText(itemDevice, "Owner")
        deviceChannel.block = getText(itemDevice, "Block")
        deviceChannel.address = getText(itemDevice, "Address")
        deviceChannel.ipaddress = getText(itemDevice, "IPAddress")
        port = getText(itemDevice, "Port")  # noqa: N815
        if port is None or port == "":
            deviceChannel.port = 0
        else:
            deviceChannel.port = java_parse_int(port)
        deviceChannel.password = getText(itemDevice, "Password")
        longitude = getText(itemDevice, "Longitude")  # noqa: N815
        deviceChannel.longitude = _point(longitude)  # noqa: N815
        latitude = getText(itemDevice, "Latitude")  # noqa: N815
        deviceChannel.latitude = _point(latitude)  # noqa: N815
        ptzType = getText(itemDevice, "PTZType")  # noqa: N815
        if ptzType is None or ptzType == "":
            info = itemDevice.element("Info")  # noqa: N815
            infoPtzType = getText(info, "PTZType")  # noqa: N815
            deviceChannel.ptztype = 0 if infoPtzType is None or infoPtzType == "" else java_parse_long(infoPtzType)
        else:
            deviceChannel.ptztype = java_parse_long(ptzType)
        self.sipDeviceChannelService.updateChannel(device.deviceSipId, deviceChannel)
        return True


def _point(text: str | None) -> Decimal:
    """The map point: BigDecimal.valueOf(0.00) without a text, else of the parsed double."""
    return Decimal("0.00") if text is None or text == "" else Decimal(java_double(java_parse_double(text)))


__all__ = ["CatalogHandler"]
