"""com.fastbee.sip.enums.AlarmMethod (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/enums/AlarmMethod.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class AlarmMethod(JavaEnum):
    __java_name__ = "com.fastbee.sip.enums.AlarmMethod"
    __constants__ = (
        "unknown",
        "telAlarm",
        "devAlarm",
        "smsAlarm",
        "gpsAlarm",
        "videoAlarm",
        "devErrorAlarm",
        "other",
    )

    unknown = "unknown"
    telAlarm = "telAlarm"
    devAlarm = "devAlarm"
    smsAlarm = "smsAlarm"
    gpsAlarm = "gpsAlarm"
    videoAlarm = "videoAlarm"
    devErrorAlarm = "devErrorAlarm"
    other = "other"

    # the (value, text) of each constant
    __texts__ = {
        "unknown": ("0", "未知"),
        "telAlarm": ("1", "电话报警"),
        "devAlarm": ("2", "设备报警"),
        "smsAlarm": ("3", "短信报警"),
        "gpsAlarm": ("4", "GPS报警"),
        "videoAlarm": ("5", "视频报警"),
        "devErrorAlarm": ("6", "设备故障报警"),
        "other": ("7", "其他报警"),
    }


AlarmMethod.unknown = AlarmMethod("unknown")
AlarmMethod.telAlarm = AlarmMethod("telAlarm")
AlarmMethod.devAlarm = AlarmMethod("devAlarm")
AlarmMethod.smsAlarm = AlarmMethod("smsAlarm")
AlarmMethod.gpsAlarm = AlarmMethod("gpsAlarm")
AlarmMethod.videoAlarm = AlarmMethod("videoAlarm")
AlarmMethod.devErrorAlarm = AlarmMethod("devErrorAlarm")
AlarmMethod.other = AlarmMethod("other")
