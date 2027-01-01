"""com.fastbee.sip.server.msg.CatalogInfo (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/CatalogInfo.java)."""


from __future__ import annotations

from typing import TYPE_CHECKING

from fastbee.app.sip.server.sip_message import SipMessage
from fastbee.app.sip.util.sip_util import safeString
from fastbee.web.text import java_parse_int, java_str

if TYPE_CHECKING:
    from fastbee.app.sip.model.gb28181_device_channel import GB28181DeviceChannel


class CatalogInfo(SipMessage):
    __xml__ = (
        ("DeviceID", "deviceId", "str"),
        ("SN", "sn", "str"),
        ("SumNum", "_sumNum", "str"),
        ("DeviceList", "channelList", "list:GB28181DeviceChannel"),
    )

    def __init__(self) -> None:
        self.deviceId: str | None = None  # noqa: N806  # @JacksonXmlProperty(localName = "DeviceID")
        self.sn: str | None = None  # noqa: N806
        self._sumNum: str | None = None  # noqa: N806  # @JacksonXmlProperty(localName = "SumNum")
        self.channelList: list["GB28181DeviceChannel"] | None = None  # noqa: N806

    def getDeviceId(self) -> str | None:  # noqa: N802
        return None

    def getSn(self) -> str | None:  # noqa: N802
        return None

    def totalPart(self) -> int:  # noqa: N802
        return self.getSumNum()

    def numberOfPart(self) -> int:  # noqa: N802
        return 0 if self.channelList is None else len(self.channelList)

    def getSumNum(self) -> int:  # noqa: N802
        return 0 if self._sumNum is None else java_parse_int(self._sumNum)

    def setSumNum(self, sumNum: int) -> None:  # noqa: N802
        self._sumNum = java_str(sumNum)

    def getChannelList(self) -> list:  # noqa: N802
        return self.channelList

    def toXml(self, charset: str) -> str:  # noqa: N802
        body = (
            '<?xml version="1.0" encoding="' + charset + '"?>\n'
            "<Response>\n"
            "<CmdType>Catalog</CmdType>\n"
            "<SN>" + java_str(self.getSn()) + "</SN>\n"
            "<DeviceID>" + java_str(self.getDeviceId()) + "</DeviceID>\n"
            "<Result>OK</Result>\n"
            "<SumNum>" + java_str(self.getSumNum()) + "</SumNum>\n"
            '<DeviceList Num="' + java_str(len(self.getChannelList())) + '">'
        )

        for channel in self.getChannelList():
            body += (
                "<Item>\n"
                "<DeviceID>" + java_str(channel.channelId) + "</DeviceID>\n"
                "<Name>" + safeString(channel.name) + "</Name>\n"
                "<Manufacturer>" + safeString(channel.manufacturer) + "</Manufacturer>\n"
                "<Model>" + safeString(channel.model) + "</Model>\n"
                "<Owner>" + safeString(channel.owner) + "</Owner>\n"
                "<CivilCode>" + safeString(channel.civilCode) + "</CivilCode>\n"
                "<Block>" + safeString(channel.block) + "</Block>\n"
                "<Address>" + safeString(channel.address) + "</Address>\n"
                "<Parental>" + safeString(channel.parental) + "</Parental>\n"
                "<ParentID>" + safeString(channel.parentId) + "</ParentID>\n"
                "<SafetyWay>" + safeString(channel.safetyWay) + "</SafetyWay>\n"
                "<RegisterWay>" + safeString(channel.registerWay) + "</RegisterWay>\n"
                "<CertNum>" + safeString(channel.certNum) + "</CertNum>\n"
                "<Certifiable>" + safeString(channel.certifiable) + "</Certifiable>\n"
                "<ErrCode>" + safeString(channel.errCode) + "</ErrCode>\n"
                "<EndTime>" + safeString(channel.endTime) + "</EndTime>\n"
                "<Secrecy>" + safeString(channel.secrecy) + "</Secrecy>\n"
                "<IPAddress>" + safeString(channel.ipAddress) + "</IPAddress>\n"
                "<Port>" + safeString(channel.port) + "</Port>\n"
                "<Password>" + safeString(channel.password) + "</Password>\n"
                "<Status>" + java_str(channel.status.code) + "</Status>\n"
                "<Longitude>" + safeString(channel.longitude) + "</Longitude>\n"
                "<Latitude>" + safeString(channel.latitude) + "</Latitude>\n"
            )
            if channel.info is not None:
                body += "<Info>" + channel.info.toXML() + "</Info>\n"

            body += "</Item>\n"
        body += "</DeviceList>\n</Response>"
        return body
