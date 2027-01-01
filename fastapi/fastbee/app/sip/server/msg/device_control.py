"""com.fastbee.sip.server.msg.DeviceControl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/DeviceControl.java)."""


from __future__ import annotations

# the keys of the Map<Direct, Integer> setPtzDirect takes
from fastbee.app.sip.enums.direct import Direct as direct_enum
from fastbee.app.sip.server.sip_message import SipMessage
from fastbee.web.text import java_str

# Direct's private final int code of each constant (the generated enum carries the names alone)
_CODES = {"UP": 0x08, "DOWN": 0x04, "LEFT": 0x02, "RIGHT": 0x01, "ZOOM_IN": 0x10, "ZOOM_OUT": 0x20, "STOP": 0}


def _merge(direct, code: int) -> int:
    """Direct.merge(int code): the constant's bit ORed in; STOP's override answers the code itself."""
    return code if str(direct) == "STOP" else code | _CODES[str(direct)]


class DeviceControl(SipMessage):
    __xml__ = (
        ("DeviceID", "deviceId", "str"),
        ("SN", "sn", "str"),
        ("PTZCmd", "ptzCmd", "str"),
        ("RecordCmd", "recordCmd", "str"),
        ("GuardCmd", "guardCmd", "str"),
        ("AlarmCmd", "alarmCmd", "str"),
        ("IFameCmd", "iFameCmd", "str"),
        ("DragZoomIn", "dragZoomIn", "bean:DragZoom"),
        ("DragZoomOut", "dragZoomOut", "bean:DragZoom"),
    )

    def __init__(self) -> None:
        self.deviceId: str | None = None  # noqa: N806  @JacksonXmlProperty(localName = "DeviceID")
        self.sn: str | None = None  # noqa: N806
        self.ptzCmd: str | None = None  # noqa: N806
        self.recordCmd: str | None = None  # noqa: N806
        self.guardCmd: str | None = None  # noqa: N806
        self.alarmCmd: str | None = None  # noqa: N806
        self.iFameCmd: str | None = None  # noqa: N806
        self.dragZoomIn = None  # DragZoom  # noqa: N806
        self.dragZoomOut = None  # DragZoom  # noqa: N806

    def setPtzDirect(self, directAndSpeed: dict) -> "DeviceControl":  # noqa: N802
        """directAndSpeed is a Map<Direct, Integer>: one entry here, in its HashMap order."""
        code = 0
        cmd = "A50F4D"
        for direct, speed in directAndSpeed.items():
            code = _merge(direct, code)
        # 控制码
        cmd += "%02X" % code
        # 水平控制速度
        lrSpeed = directAndSpeed.get(direct_enum.LEFT, directAndSpeed.get(direct_enum.RIGHT, 0))
        cmd += "%02X" % lrSpeed
        # 垂直控制速度
        udSpeed = directAndSpeed.get(direct_enum.UP, directAndSpeed.get(direct_enum.DOWN, 0))
        cmd += "%02X" % udSpeed
        # 缩放控制速度
        zoomSpeed = directAndSpeed.get(direct_enum.ZOOM_IN, directAndSpeed.get(direct_enum.ZOOM_OUT, 0)) & 0xF
        cmd += "%X" % zoomSpeed
        cmd += "0"

        # 校验码
        checkCode = (0xA5 + 0x0F + 0x4D + code + lrSpeed + udSpeed + (zoomSpeed << 4)) % 256
        cmd += "%02X" % checkCode
        self.setPtzCmd(cmd)
        return self

    def setPtzCmd(self, ptzCmd: str) -> None:  # noqa: N802
        self.ptzCmd = ptzCmd

    def getPtzCmd(self) -> str | None:  # noqa: N802
        return self.ptzCmd

    def toXml(self, sn: int, charset: str) -> str:  # noqa: N802
        joiner = [
            '<?xml version="1.0" encoding="' + charset + '"?>',
            "<Control>",
            "<CmdType>DeviceControl</CmdType>",
            "<SN>" + java_str(sn) + "</SN>",
            "<DeviceID>" + java_str(self.deviceId) + "</DeviceID>",
        ]

        if self.isPtzControl():
            joiner.append("<PTZCmd>" + java_str(self.getPtzCmd()) + "</PTZCmd>")

        joiner += [
            "<Info>",
            "<ControlPriority>10</ControlPriority>",
            "</Info>",
            "</Control>",
        ]

        return "\n".join(joiner)

    def getDeviceId(self) -> str | None:  # noqa: N802
        return None

    def getSn(self) -> str | None:  # noqa: N802
        return None

    def isPtzControl(self) -> bool:  # noqa: N802
        return self.ptzCmd is not None and self.ptzCmd.strip() != ""

    def __str__(self) -> str:
        return _to_string(self)


class DragZoom:
    __xml__ = (
        ("Length", "length", "int"),
        ("Width", "width", "int"),
        ("MidPointX", "midPointX", "int"),
        ("MidPointY", "midPointY", "int"),
        ("LengthX", "lengthX", "int"),
        ("LengthY", "lengthY", "int"),
    )

    # 播放窗口长度像素值
    def __init__(self) -> None:
        self.length: int = 0
        # 播放窗口宽度像素值
        self.width: int = 0
        # 拉框中心的横轴坐标像素值
        self.midPointX: int = 0  # noqa: N806
        # 拉框中心的纵轴坐标像素值
        self.midPointY: int = 0  # noqa: N806
        # 拉框长度像素值
        self.lengthX: int = 0  # noqa: N806
        # 拉框宽度像素值
        self.lengthY: int = 0  # noqa: N806


# 看守位控制命令
class HomePosition:
    def __init__(self) -> None:
        # 看守位使能1:开启,0:关闭
        self.enabled: int = 0
        # 自动归位时间间隔,开启看守位时使用,单位:秒(s)
        self.resetTime: int | None = None  # noqa: N806
        # 调用预置位编号,开启看守位时使用,取值范围0~255
        self.presetIndex: int | None = None  # noqa: N806
    """@ToString: DeviceControl(deviceId=..., sn=..., ptzCmd=..., ...)."""


class AlarmCmdInfo:
    def __init__(self) -> None:
        # 复位报警的报警方式属性
        self.alarmMethod: str | None = None  # noqa: N806
        self.alarmType: str | None = None  # noqa: N806


def _to_string(control: DeviceControl) -> str:

    parts = []
    for name in (
        "deviceId",
        "sn",
        "ptzCmd",
        "recordCmd",
        "guardCmd",
        "alarmCmd",
        "iFameCmd",
        "dragZoomIn",
        "dragZoomOut",
    ):
        parts.append(f"{name}={getattr(control, name)}")
    return "DeviceControl(" + ", ".join(parts) + ")"
