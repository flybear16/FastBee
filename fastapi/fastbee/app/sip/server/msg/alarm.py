"""com.fastbee.sip.server.msg.Alarm (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/Alarm.java)."""

from __future__ import annotations

from fastbee.app.sip.server.sip_message import SipMessage
from fastbee.web.jdtoa import java_float
from fastbee.web.text import java_str


class Alarm(SipMessage):
    # the XmlMapper's elements: the @JacksonXmlProperty localName, the field, its type
    __xml__ = (
        ("DeviceID", "deviceId", "str"),
        ("AlarmPriority", "alarmPriority", "str"),
        ("AlarmTime", "alarmTime", "str"),
        ("AlarmMethod", "alarmMethod", "enum:AlarmMethod"),
        ("Longitude", "longitude", "float"),
        ("Latitude", "latitude", "float"),
        ("AlarmDescription", "description", "str"),
        ("Info", "info", "bean:Info"),
        ("SN", "sn", "str"),
    )

    def __init__(self) -> None:
        self.deviceId: str | None = None  # noqa: N806  @JacksonXmlProperty(localName = "DeviceID")
        self.alarmPriority: str | None = None  # noqa: N806
        self.alarmTime: str | None = None  # noqa: N806
        self.alarmMethod = None  # AlarmMethod  # noqa: N806
        self.longitude: float | None = None  # Float
        self.latitude: float | None = None  # Float
        self.description: str | None = None  # @JacksonXmlProperty(localName = "AlarmDescription")
        self.info = None  # Info  # @JacksonXmlProperty(localName = "Info")
        self.sn: str | None = None  # noqa: N806

    def getDeviceId(self) -> str | None:  # noqa: N802
        return self.deviceId

    def getSn(self) -> str | None:  # noqa: N802
        return self.sn

    def __str__(self) -> str:  # @ToString
        return (
            "Alarm(deviceId=" + java_str(self.deviceId) + ", alarmPriority=" + java_str(self.alarmPriority)
            + ", alarmTime=" + java_str(self.alarmTime) + ", alarmMethod=" + java_str(self.alarmMethod)
            + ", longitude=" + _float(self.longitude) + ", latitude=" + _float(self.latitude)
            + ", description=" + java_str(self.description) + ", info=" + _info(self.info)
            + ", sn=" + java_str(self.sn) + ")"
        )


def _float(value) -> str:  # a Float field
    if value is None:
        return "null"
    try:
        return java_float(float(value))
    except ValueError:  # a text Jackson would not have read into the field
        return java_str(value)


def _info(info) -> str:  # Alarm.Info has no toString of its own
    return "null" if info is None else "com.fastbee.sip.server.msg.Alarm$Info@" + format(id(info) & 0xFFFFFFFF, "x")


class Info:
    __xml__ = (
        ("AlarmType", "alarmType", "str"),
        ("AlarmTypeParam", "alarmTypeParam", "bean:AlarmTypeParam"),
    )

    def __init__(self) -> None:
        self.alarmType: str | None = None  # noqa: N806  # @JacksonXmlProperty(localName = "AlarmType")
        self.alarmTypeParam = None  # AlarmTypeParam  # noqa: N806

    def getAlarmTypeEnum(self, method):  # noqa: N802
        """Optional<AlarmType> getAlarmTypeEnum(AlarmMethod)."""
        from fastbee.app.sip.enums.alarm_type import of

        return of(method, self.alarmType)


class AlarmTypeParam:
    __xml__ = (("EventType", "eventType", "str"),)

    # 1-进入区域;2-离开区域
    def __init__(self) -> None:
        self.eventType: str | None = None  # noqa: N806  # @JacksonXmlProperty(localName = "EventType")
