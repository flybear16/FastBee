"""com.fastbee.sip.server.msg.ConfigDownload (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/ConfigDownload.java)."""

from __future__ import annotations

from fastbee.app.sip.server.sip_message import SipMessage
from fastbee.web.text import java_str


class ConfigDownload(SipMessage):
    __xml__ = (
        ("DeviceID", "deviceId", "str"),
        ("SN", "sn", "str"),
        ("ConfigType", "configType", "str"),
        ("BasicParam", "basicParam", "bean:BasicParam"),
        ("VideoParamOp", "videoParamOp", "bean:VideoParamOp"),
    )

    def __init__(self) -> None:
        self.deviceId: str | None = None  # noqa: N806  @JacksonXmlProperty(localName = "DeviceID")
        self.sn: str | None = None  # noqa: N806
        self.configType: str | None = None  # noqa: N806  @JacksonXmlProperty(localName = "ConfigType")
        self.basicParam = None  # BasicParam  # noqa: N806
        self.videoParamOp = None  # VideoParamOp  # noqa: N806

    def toXml(self, sn: int, charset: str) -> str:  # noqa: N802
        joiner = [
            '<?xml version="1.0" encoding="' + charset + '"?>',
            "<Query>",
            "<CmdType>ConfigDownload</CmdType>",
            "<SN>" + java_str(sn) + "</SN>",
            "<DeviceID>" + java_str(self.deviceId) + "</DeviceID>",
        ]

        if self.configTypeIs(ConfigType.BasicParam) and self.basicParam is not None:
            joiner.append("<BasicParam>" + self.basicParam.toXml() + "</BasicParam>")

        joiner += [
            "<Info></Info>",
            "</Query>",
        ]

        return "\r\n".join(joiner)

    def __str__(self) -> str:
        """JSON.toJSONString(this, SerializerFeature.PrettyFormat)."""
        from fastbee.fastjson import dumps

        return dumps(self, class_names=False)

    def configTypeIs(self, type) -> bool:  # noqa: N802, A002
        return str(type) == self.configType

    def getDeviceId(self) -> str | None:  # noqa: N802
        return None

    def getSn(self) -> str | None:  # noqa: N802
        return None


class ConfigType:
    BasicParam = "BasicParam"
    VideoParamOpt = "VideoParamOpt"
    SVACEncodeConfig = "SVACEncodeConfig"
    SVACDecodeConfig = "SVACDecodeConfig"


class BasicParam:
    __xml__ = (
        ("Name", "name", "str"),
        ("Expiration", "expiration", "str"),
        ("HeartBeatInterval", "heartBeatInterval", "int"),
        ("HeartBeatCount", "heartBeatCount", "int"),
        ("PositionCapability", "positionCapability", "int"),
        ("Longitude", "longitude", "float"),
        ("Latitude", "latitude", "float"),
    )

    def __init__(self) -> None:
        self.name: str | None = None  # @JacksonXmlProperty(localName = "Name")
        self.expiration: str | None = None  # @JacksonXmlProperty(localName = "Expiration")
        self.heartBeatInterval: int = 0  # noqa: N806
        self.heartBeatCount: int = 5  # noqa: N806
        self.positionCapability: int = 0  # noqa: N806
        self.longitude: float = 0.0
        self.latitude: float = 0.0

    def toXml(self) -> str:  # noqa: N802
        joiner = [
            "<Name>" + java_str(self.name) + "</Name>",
            "<Expiration>" + java_str(self.expiration) + "</Expiration>",
            "<HeartBeatInterval>" + java_str(self.heartBeatInterval) + "</HeartBeatInterval>",
            "<HeartBeatCount>" + java_str(self.heartBeatCount) + "</HeartBeatCount>",
            "<PositionCapability>" + java_str(self.positionCapability) + "</PositionCapability>",
            "<Longitude>" + java_str(self.longitude) + "</Longitude>",
            "<Latitude>" + java_str(self.latitude) + "</Latitude>",
        ]
        return "\n".join(joiner)


class VideoParamOp:
    __xml__ = (
        ("DownloadSpeed", "downloadSpeed", "str"),
        ("Resolution", "resolution", "str"),
    )

    def __init__(self) -> None:
        self.downloadSpeed: str | None = None  # @JacksonXmlProperty(localName = "DownloadSpeed")
        self.resolution: str | None = None  # @JacksonXmlProperty(localName = "Resolution")
