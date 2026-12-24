"""com.fastbee.sip.server.msg.Alarm (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/Alarm.java)."""

from __future__ import annotations

from fastbee.app.sip.server.sip_message import SipMessage


class Alarm(SipMessage):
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


class Info:
    def __init__(self) -> None:
        self.alarmType: str | None = None  # noqa: N806  # @JacksonXmlProperty(localName = "AlarmType")
        self.alarmTypeParam = None  # AlarmTypeParam  # noqa: N806

    def getAlarmTypeEnum(self, method):  # noqa: N802
        """Optional<AlarmType> getAlarmTypeEnum(AlarmMethod)."""
        from fastbee.app.sip.enums.alarm_type import of

        return of(method, self.alarmType)


class AlarmTypeParam:
    # 1-进入区域;2-离开区域
    def __init__(self) -> None:
        self.eventType: str | None = None  # noqa: N806  # @JacksonXmlProperty(localName = "EventType")
