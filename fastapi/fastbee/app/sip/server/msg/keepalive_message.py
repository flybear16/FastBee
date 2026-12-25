"""com.fastbee.sip.server.msg.KeepaliveMessage (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/msg/KeepaliveMessage.java)."""

from __future__ import annotations

from fastbee.app.sip.server.sip_message import SipMessage


class KeepaliveMessage(SipMessage):
    __xml__ = (
        ("DeviceID", "deviceId", "str"),
        ("Status", "status", "str"),
        ("SN", "sn", "str"),
    )

    def __init__(self) -> None:
        self.deviceId: str | None = None  # noqa: N806  @JacksonXmlProperty(localName = "DeviceID")
        self.status: str | None = None  # @JacksonXmlProperty(localName = "Status")
        self.sn: str | None = None  # noqa: N806

    def getDeviceId(self) -> str | None:  # noqa: N802
        return None

    def getSn(self) -> str | None:  # noqa: N802
        return None
