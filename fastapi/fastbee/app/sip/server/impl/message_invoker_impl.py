"""com.fastbee.sip.server.impl.MessageInvokerImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/impl/MessageInvokerImpl.java)."""

from __future__ import annotations

import logging
import random
import xml.etree.ElementTree as ElementTree

from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.impl.request_builder_impl import RequestBuilderImpl
from fastbee.app.sip.server.jain_sip import SipFactory
from fastbee.app.sip.server.msg.alarm import Alarm
from fastbee.app.sip.server.msg.catalog_info import CatalogInfo
from fastbee.app.sip.server.msg.config_download import ConfigDownload
from fastbee.app.sip.server.msg.device_control import DeviceControl
from fastbee.app.sip.server.msg.gb28181_device import GB28181Device
from fastbee.app.sip.server.msg.keepalive_message import KeepaliveMessage
from fastbee.app.sip.util.sip_util import SipUtil
from fastbee.web import container

log = logging.getLogger("fastbee.MessageInvokerImpl")

mapper = object()  # static XmlMapper mapper


class MessageInvokerImpl:
    def __init__(self) -> None:
        self.sipFactory = SipFactory.getInstance()  # @Autowired SipFactory  # noqa: N806
        self.sipConfigService = container.bean("com.fastbee.sip.service.ISipConfigService")  # noqa: N806
        self.sipserver = sip_layer.udpSipServer()  # @Qualifier("udpSipServer") SipProvider

    def sendRequest(  # noqa: N802
        self,
        body_builder,
        request_method: str,
        device,
        via_tag: str | None,
        from_tag: str | None,
        to_tag: str | None,
        *headers,
    ) -> None:
        id = int((random.random() * 9 + 1) * 100000)  # noqa: A001  # (int) ((Math.random() * 9 + 1) * 100000)
        self.createTransaction(
            request_method, body_builder(id), device.deviceSipId, device, via_tag, from_tag, to_tag, *headers
        )

    def createTransaction(  # noqa: N802
        self,
        method: str,
        xml: str,
        deviceId: str,  # noqa: N803
        device,
        via_tag: str | None,
        from_tag: str | None,
        to_tag: str | None,
        *headers,
    ):
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(device.deviceSipId)  # noqa: N806
        request = (
            RequestBuilderImpl(self.sipFactory)
            .requestLine_(deviceId, device.ip, device.port)
            .method_(method)
            .user_(device.deviceSipId)
            .via(sipConfig.ip, sipConfig.port, device.transport, via_tag)
            .from_(sipConfig.serverSipid, sipConfig.ip + ":" + java_text(sipConfig.port), from_tag)
            .to(deviceId, device.hostAndPort, to_tag)
            .contentxml(xml.encode("GB2312", "replace"))
            .contact(sipConfig.serverSipid, sipConfig.port)
            .build(self.sipserver.getNewCallId())
        )
        log.debug("prepare SIP request \n%s", request)
        for header in headers:
            request.addHeader(header)
        return self.transmitRequest(request)

    def transmitRequest(self, request):  # noqa: N802
        clientTransaction = self.sipserver.getNewClientTransaction(request)  # noqa: N806
        clientTransaction.sendRequest()
        return clientTransaction

    def subscribe(  # noqa: N802
        self,
        device,
        start_alarm_priority: int,
        end_alarm_priority: int,
        expires: int,
        alarm_method: str,
        start_alarm_time,
        end_alarm_time,
    ) -> None:
        startAlarmTimeString = "" if start_alarm_time is None else SipUtil.dateToISO8601(start_alarm_time)  # noqa: N806
        endAlarmTimeString = "" if end_alarm_time is None else SipUtil.dateToISO8601(end_alarm_time)  # noqa: N806
        expiresHeader = self.sipFactory.createHeaderFactory().createExpiresHeader(expires)  # noqa: N806
        eventHeader = self.sipFactory.createHeaderFactory().createEventHeader("presemce")  # noqa: N806
        self.sendRequest(
            lambda sn: (
                '<?xml version="1.0" encoding="GB2312"?>\r\n'
                + "<Query>\r\n"
                + "<CmdType>Alarm</CmdType>\r\n"
                + "<SN>"
                + sn
                + "</SN>\r\n"
                + "<DeviceID>"
                + device.deviceSipId
                + "</DeviceID>\r\n"
                + "<StartAlarmPriority>"
                + str(start_alarm_priority)
                + "</StartAlarmPriority>\n"
                + "<EndAlarmPriority>"
                + str(end_alarm_priority)
                + "</EndAlarmPriority>\n"
                + "<AlarmMethod>"
                + alarm_method
                + "</AlarmMethod>\n"
                + "<StartTime>"
                + startAlarmTimeString
                + "</StartTime>\n"
                + "<EndTime>"
                + endAlarmTimeString
                + "</EndTime>\n"
                + "</Query>\r\n"
            ),
            "SUBSCRIBE",
            device,
            None,
            "AK32B1U8DKDrA",
            None,
            expiresHeader,
            eventHeader,
        )

    def deviceControl(self, device, command: DeviceControl) -> None:  # noqa: N802
        self.sendRequest(
            lambda sn: command.toXml(sn, "GB2312"),
            "MESSAGE",
            device,
            "ViaPtzBranch",
            "FromPtzTag",
            None,
        )

    def deviceInfoQuery(self, device) -> bool:  # noqa: N802
        self.sendRequest(
            lambda sn: (
                '<?xml version="1.0" encoding="GB2312"?>\r\n'
                + "<Query>\r\n"
                + "<CmdType>DeviceInfo</CmdType>\r\n"
                + "<SN>"
                + sn
                + "</SN>\r\n"
                + "<DeviceID>"
                + device.deviceSipId
                + "</DeviceID>\r\n"
                + "</Query>\r\n"
            ),
            "MESSAGE",
            device,
            "ViaDeviceInfoBranch",
            "FromDeviceInfoTag",
            "ToDeviceInfoTag",
        )
        return True

    def catalogQuery(self, device) -> bool:  # noqa: N802
        self.sendRequest(
            lambda sn: (
                '<?xml version="1.0" encoding="GB2312"?>\r\n'
                + "<Query>\r\n"
                + "<CmdType>Catalog</CmdType>\r\n"
                + "<SN>"
                + sn
                + "</SN>\r\n"
                + "<DeviceID>"
                + device.deviceSipId
                + "</DeviceID>\r\n"
                + "</Query>\r\n"
            ),
            "MESSAGE",
            device,
            "ViaCatalogBranch",
            "FromCatalogTag",
            None,
        )
        return True

    def messageToObj(self, event):  # noqa: N802
        try:
            request = event.request
            if request.method not in ("MESSAGE", "NOTIFY", "SUBSCRIBE") or request.getRawContent() is None:
                return None
            content = request.getRawContent().decode("GB2312")
            jsonNode = ElementTree.fromstring(_strip_newlines(content))  # mapper.readTree(content)
            cmdType = jsonNode.get("CmdType") if jsonNode.tag != "CmdType" else jsonNode.text
            if cmdType is None:
                cmdType = _find_text(jsonNode, "CmdType")
            converter = valueConverter.get(cmdType)
            if converter is not None:
                return converter(content)
        except Exception as error:  # noqa: BLE001  # catch (Throwable error)
            log.error("handle SIP message error \n%s\n%s", event.request, error)
        return None


def java_text(value) -> str:
    from fastbee.web.text import java_str

    return java_str(value)


def _strip_newlines(content: str) -> str:
    """mapper.readValue(xml.replace("\\r\\n", "").replace("\\n", ""), tClass)."""
    return content.replace("\r\n", "").replace("\n", "")


def _find_text(node, name: str) -> str | None:
    for child in node.iter():
        if child.tag == name:
            return child.text
    return None


def _xml_to_object(content: str, target_type) -> object:
    """The XmlMapper read the mapper is configured for: unknown properties are dropped, an empty
    string is null.  One level of nested elements goes to the nested bean the field declares."""
    root = ElementTree.fromstring(_strip_newlines(content))
    fields = getattr(target_type, "__xml_names__", None) or {}
    instance = target_type()
    for child in root:
        attribute = fields.get(child.tag, _snake(child.tag))
        value = child.text
        nested = _nested_type(target_type, attribute)
        if nested is not None and len(child):
            value = _element_to_object(child, nested)
        setattr(instance, attribute, value)
    return instance


def _element_to_object(element, target_type) -> object:
    fields = getattr(target_type, "__xml_names__", None) or {}
    instance = target_type()
    for child in element:
        attribute = fields.get(child.tag, _snake(child.tag))
        setattr(instance, attribute, child.text)
    return instance


def _nested_type(target_type, attribute: str) -> type | None:
    annotations = getattr(target_type, "__annotations__", {})
    return annotations.get(attribute)


def _snake(name: str) -> str:
    return "".join("_" + part.lower() if part.isupper() else part for part in name).lstrip("_")


def jsonNodeToObject(content: str, target_type) -> object:  # noqa: N802
    return _xml_to_object(content, target_type)


# static Map<String, Function<String, SipMessage>> valueConverter
valueConverter: dict[str, object] = {
    "DeviceInfo": lambda xml: jsonNodeToObject(xml, GB28181Device),
    "Keepalive": lambda xml: jsonNodeToObject(xml, KeepaliveMessage),
    "Catalog": lambda xml: jsonNodeToObject(xml, CatalogInfo),
    "Alarm": lambda xml: jsonNodeToObject(xml, Alarm),
    "ConfigDownload": lambda xml: jsonNodeToObject(xml, ConfigDownload),
    "DeviceControl": lambda xml: jsonNodeToObject(xml, DeviceControl),
}
