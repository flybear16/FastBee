"""com.fastbee.sip.server.impl.MessageInvokerImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/impl/MessageInvokerImpl.java)."""

from __future__ import annotations

import logging
import random
import struct
import sys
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
from fastbee.web.errors import JavaError, NullPointerException, stack_trace
from fastbee.web.text import java_parse_double, java_parse_int, java_parse_long

log = logging.getLogger("com.fastbee.sip.server.impl.MessageInvokerImpl")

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
                + java_text(sn)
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
                + java_text(sn)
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
                + java_text(sn)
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
            request = event.getRequest()
            if request.getMethod() not in ("MESSAGE", "NOTIFY", "SUBSCRIBE") or request.getRawContent() is None:
                return None
            content = request.getRawContent().decode("GB2312")
            jsonNode = ElementTree.fromstring(_without_declaration(content))  # mapper.readTree(content)
            cmdTypeNode = jsonNode.find("CmdType")  # jsonNode.get("CmdType")
            if cmdTypeNode is None:  # .asText() on a missing node
                raise NullPointerException(None)
            cmdType = cmdTypeNode.text or ""  # noqa: N815  .asText()
            converter = valueConverter.get(cmdType)
            if converter is not None:
                return converter(content)
        except Exception as error:  # noqa: BLE001  # catch (Throwable error)
            log.error("handle SIP message error \n%s\n%s", event.getRequest(), stack_trace(error))
        return None


def _without_declaration(content: str) -> str:
    """The tree is read from the content as it came; its text matters only for the CmdType."""
    if content.lstrip().startswith("<?xml"):
        end = content.find("?>")
        return content[end + 2 :].lstrip() if end >= 0 else content
    return content


def java_text(value) -> str:
    from fastbee.web.text import java_str

    return java_str(value)


def _strip_newlines(content: str) -> str:
    """mapper.readValue(xml.replace("\\r\\n", "").replace("\\n", ""), tClass)."""
    return content.replace("\r\n", "").replace("\n", "")


def _java_float(text: str) -> float:
    """Float.parseFloat: the nearest float of the text's double."""
    value = java_parse_double(text)
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _enum(enum_class, text: str):
    """Jackson's enum read: the constant's name, its trimmed name, then — the constants of
    AlarmMethod being declared in the order of their values — the index of a number; anything
    else the InvalidFormatException that ends the read."""
    found = getattr(enum_class, text, None) if text.isidentifier() else None
    if isinstance(found, enum_class):
        return found
    found = getattr(enum_class, text.strip(), None) if text.strip().isidentifier() else None
    if isinstance(found, enum_class):
        return found
    if text.strip().isdigit():
        index = int(text.strip())
        if index < len(enum_class.__constants__):
            return getattr(enum_class, enum_class.__constants__[index])
    names = ", ".join(enum_class.__constants__)
    raise JavaError(
        f'Cannot deserialize value of type `{enum_class.__java_name__}` from String "{text}": '
        f"not one of the values accepted for Enum class: [{names}]",
        "com.fasterxml.jackson.databind.exc.InvalidFormatException",
    )


def _boolean(text: str) -> bool:
    """Jackson's boolean read of a text: true/false in any case, else a number's."""
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    try:
        return java_parse_int(text.strip()) != 0
    except JavaError:
        raise JavaError(
            f'Cannot deserialize value of type `boolean` from String "{text}": only "true" or "false" recognized',
            "com.fasterxml.jackson.databind.exc.InvalidFormatException",
        ) from None


def _kind(owner, kind: str):
    """The converter of a field's kind: a Java scalar's name, ``enum:<Class>``, ``bean:<Class>``
    or ``list:<Class>`` (a class of the owner's module)."""
    from fastbee.app.sip.enums.alarm_method import AlarmMethod
    if kind == "str":
        return lambda child, owner: child.text or ""
    if kind == "int":
        return lambda child, owner: java_parse_int((child.text or "").strip()) if (child.text or "").strip() else 0
    if kind == "long":
        return lambda child, owner: java_parse_long((child.text or "").strip()) if (child.text or "").strip() else 0
    if kind == "float":
        return lambda child, owner: None if not (child.text or "").strip() or child.text.strip() == "null" else _java_float(child.text)
    if kind == "double":
        return lambda child, owner: None if not (child.text or "").strip() or child.text.strip() == "null" else java_parse_double(child.text)
    if kind == "boolean":
        return lambda child, owner: _boolean(child.text or "")
    if kind == "raw":  # an enum the port keeps as its text
        return lambda child, owner: child.text or ""
    if kind.startswith("enum:"):
        enum_class = {"AlarmMethod": AlarmMethod}.get(kind[5:])
        if enum_class is None:
            return lambda child, owner: child.text or ""
        return lambda child, owner: _enum(enum_class, child.text or "")
    if kind.startswith("bean:"):
        bean = getattr(sys.modules[owner.__module__], kind[5:], None)
        if bean is None and kind == "bean:Info":  # the generated GB28181DeviceChannel's Info
            from fastbee.app.sip.model import gb28181_device_channel as channel_model

            bean = channel_model.Info

        def read_bean(child, owner, bean=bean):
            if bean is None:
                return None
            if not (child.text or "").strip() and len(child) == 0:  # ACCEPT_EMPTY_STRING_AS_NULL_OBJECT
                return None
            return _read_bean(bean, child)

        return read_bean
    if kind.startswith("list:"):
        name = kind[5:]
        item = str if name == "str" else getattr(sys.modules[owner.__module__], name, None)
        if item is None and name == "GB28181DeviceChannel":  # catalog_info names it under TYPE_CHECKING
            from fastbee.app.sip.model.gb28181_device_channel import GB28181DeviceChannel

            item = GB28181DeviceChannel

        def read_list(child, owner, item=item):
            if item is None:
                return None
            if not (child.text or "").strip() and len(child) == 0:  # ACCEPT_EMPTY_ARRAY_AS_NULL_OBJECT
                return None
            if item is str:  # ACCEPT_SINGLE_VALUE_AS_ARRAY
                return [element.text or "" for element in child]
            return [_read_bean(item, element) for element in child]

        return read_list
    raise KeyError(kind)


# the generated GB28181DeviceChannel and its Info hold their fields only: their elements are
# listed here (a @JacksonXmlProperty localName, the field, its type); the enums the port keeps
# as texts (PTZType, ChannelStatus) read as "raw"
_CHANNEL_XML = (
    ("itemType", "type", "str"),
    ("DeviceID", "channelId", "str"),
    ("Name", "name", "str"),
    ("Manufacturer", "manufacturer", "str"),
    ("Model", "model", "str"),
    ("Owner", "owner", "str"),
    ("CivilCode", "civilCode", "str"),
    ("Block", "block", "str"),
    ("Address", "address", "str"),
    ("Parental", "parental", "int"),
    ("ParentID", "parentId", "str"),
    ("SafetyWay", "safetyWay", "int"),
    ("RegisterWay", "registerWay", "str"),
    ("CertNum", "certNum", "str"),
    ("Certifiable", "certifiable", "int"),
    ("ErrCode", "errCode", "int"),
    ("EndTime", "endTime", "str"),
    ("Secrecy", "secrecy", "str"),
    ("IpAddress", "ipAddress", "str"),
    ("Port", "port", "int"),
    ("Password", "password", "str"),
    ("Info", "info", "bean:Info"),
    ("Longitude", "longitude", "double"),
    ("Latitude", "latitude", "double"),
    ("SubCount", "subCount", "int"),
    ("Status", "status", "raw"),
    ("CatalogType", "catalogType", "str"),
    ("Event", "event", "str"),
    ("BusinessGroupID", "businessGroupId", "str"),
)
_CHANNEL_INFO_XML = (
    ("PTZType", "ptztype", "raw"),
    ("DownloadSpeed", "downloadSpeed", "str"),
)


def _schema(target_type) -> tuple:
    """The XML elements of a bean and the fields they fill: the @JacksonXmlProperty localNames
    (a @JsonProperty's name with an XmlMapper), else the property's own name."""
    declared = getattr(target_type, "__xml__", None)
    if declared is not None:
        return declared
    from fastbee.app.sip.model import gb28181_device_channel as channel_model

    if target_type is channel_model.GB28181DeviceChannel:
        return _CHANNEL_XML
    if target_type is channel_model.Info:
        return _CHANNEL_INFO_XML
    raise KeyError(target_type)


def _read_bean(target_type, element) -> object:
    """mapper.readValue(xml, tClass) for one element: each known child fills its field, the
    unknown ones are dropped (FAIL_ON_UNKNOWN_PROPERTIES is off)."""
    schema = _schema(target_type)
    converters = {name: (attribute, _kind(target_type, kind)) for name, attribute, kind in schema}
    instance = target_type()
    for child in element:
        entry = converters.get(child.tag)
        if entry is None:
            continue
        attribute, convert = entry
        setattr(instance, attribute, convert(child, target_type))
    return instance


def _xml_to_object(content: str, target_type) -> object:
    """mapper.readValue(xml.replace("\\r\\n", "").replace("\\n", ""), tClass): the root
    element's children read into a new bean."""
    root = ElementTree.fromstring(_strip_newlines(content))
    return _read_bean(target_type, root)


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
