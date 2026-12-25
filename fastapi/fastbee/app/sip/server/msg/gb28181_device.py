"""com.fastbee.sip.server.msg.GB28181Device (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/GB28181Device.java)."""

from __future__ import annotations

from fastbee.app.sip.server.sip_message import SipMessage


class StreamMode:
    """GB28181Device.StreamMode."""

    UDP = "UDP"
    TCP_ACTIVE = "TCP_ACTIVE"  # 主动模式
    TCP_PASSIVE = "TCP_PASSIVE"  # 被动模式


class GB28181Device(SipMessage):
    __xml__ = (
        ("DeviceID", "id", "str"),
        ("DeviceName", "name", "str"),
        ("Manufacturer", "manufacturer", "str"),
        ("Model", "model", "str"),
        ("Firmware", "firmware", "str"),
        ("transport", "transport", "str"),
        ("streamMode", "streamMode", "raw"),
        ("host", "host", "str"),
        ("port", "port", "int"),
        ("online", "online", "boolean"),
        ("Channel", "channelNumber", "int"),
        ("channelList", "channelList", "list:str"),
        ("SN", "sn", "str"),
        ("heartBeatInterval", "heartBeatInterval", "long"),
    )

    def __init__(self) -> None:
        self.id: str | None = None  # @JsonProperty("DeviceID")
        self.name: str | None = None  # 设备名  # @JsonProperty("DeviceName")
        self.manufacturer: str | None = None  # 生产厂商
        self.model: str | None = None  # 型号
        self.firmware: str | None = None  # 固件版本
        self.transport: str | None = None  # 传输协议 UDP/TCP
        self.streamMode: str = StreamMode.UDP  # 数据流传输模式  # noqa: N806
        self.host: str | None = None  # 访问地址
        self.port: int = 0  # 访问端口
        self.online: bool = False  # 是否在线
        self.channelNumber: int = 0  # noqa: N806  @JsonProperty("Channel")
        self.channelList: list[str] | None = None  # 通道列表
        self.sn: str | None = None  # noqa: N806  @JsonProperty("SN")
        self.heartBeatInterval: int = 300  # noqa: N806

    def getDeviceId(self) -> str | None:  # noqa: N802
        return None

    def getSn(self) -> str | None:  # noqa: N802
        return None
