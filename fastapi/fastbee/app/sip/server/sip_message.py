"""com.fastbee.sip.server.SipMessage (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/server/SipMessage.java)."""


from __future__ import annotations


class SipMessage:
    """The messages a SIP body parses into."""

    def getDeviceId(self) -> str | None:  # noqa: N802
        raise NotImplementedError

    def getSn(self) -> str | None:  # noqa: N802
        raise NotImplementedError

    def totalPart(self) -> int:  # noqa: N802
        return 1

    def numberOfPart(self) -> int:  # noqa: N802
        return 1
