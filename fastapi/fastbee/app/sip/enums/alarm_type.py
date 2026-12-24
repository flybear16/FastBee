"""com.fastbee.sip.enums.AlarmType (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/enums/AlarmType.java)."""

from __future__ import annotations

from fastbee.app.sip.enums.alarm_method import AlarmMethod
from fastbee.web.jackson import JavaEnum

# (code, text, AlarmMethod) of each constant, in declaration order
_MEMBERS = {
    "videoLost": ("1", "视频丢失报警", AlarmMethod.devAlarm),
    "videoBroken": ("2", "设备防拆报警", AlarmMethod.devAlarm),
    "diskFull": ("3", "存储设备磁盘满报警", AlarmMethod.devAlarm),
    "hot": ("4", "设备高温报警", AlarmMethod.devAlarm),
    "cold": ("5", "设备低温报警", AlarmMethod.devAlarm),
    "manual": ("1", "人工视频报警", AlarmMethod.videoAlarm),
    "moving": ("2", "运动目标检测报警", AlarmMethod.videoAlarm),
    "residual": ("3", "遗留物检测报警", AlarmMethod.videoAlarm),
    "remove": ("4", "物体移除检测报警", AlarmMethod.videoAlarm),
    "tripLine": ("5", "绊线检测报警", AlarmMethod.videoAlarm),
    "intrusion": ("6", "入侵检测报警", AlarmMethod.videoAlarm),
    "retrograde": ("7", "逆行检测报警", AlarmMethod.videoAlarm),
    "wandering": ("8", "徘徊检测报警", AlarmMethod.videoAlarm),
    "density": ("9", "密度检测报警", AlarmMethod.videoAlarm),
    "error": ("10", "视频异常检测报警", AlarmMethod.videoAlarm),
    "fastMoving": ("11", "快速移动报警", AlarmMethod.videoAlarm),
    "storageDiskError": ("1", "存储设备磁盘故障报警", AlarmMethod.devErrorAlarm),
    "storageFanError": ("2", "存储设备风扇故障报警", AlarmMethod.devErrorAlarm),
}


class AlarmType(JavaEnum):
    __java_name__ = "com.fastbee.sip.enums.AlarmType"
    __constants__ = tuple(_MEMBERS)

    @property
    def code(self) -> str:  # noqa: A003
        return _MEMBERS[str(self)][0]

    @property
    def text(self) -> str:
        return _MEMBERS[str(self)][1]

    @property
    def method(self) -> AlarmMethod:
        return _MEMBERS[str(self)][2]


def _build() -> None:
    fast_map: dict[AlarmMethod, dict[str, AlarmType]] = {}
    for name, (code, _text, method) in _MEMBERS.items():
        constant = AlarmType(name)
        setattr(AlarmType, name, constant)
        fast_map.setdefault(method, {})[code] = constant
    AlarmType.fast_map = fast_map  # type: ignore[attr-defined]


_build()


def of(method: AlarmMethod, code: str | None):
    """static Optional<AlarmType> of(AlarmMethod, String): None is Optional.empty."""
    mapping = AlarmType.fast_map.get(method)
    if mapping is None:
        return None
    return mapping.get(code)
