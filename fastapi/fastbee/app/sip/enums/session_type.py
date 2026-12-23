"""com.fastbee.sip.enums.SessionType (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/enums/SessionType.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class SessionType(JavaEnum):
    __java_name__ = "com.fastbee.sip.enums.SessionType"
    __constants__ = ('play', 'playrecord', 'playback', 'download')

    play = 'play'
    playrecord = 'playrecord'
    playback = 'playback'
    download = 'download'

SessionType.play = SessionType('play')
SessionType.playrecord = SessionType('playrecord')
SessionType.playback = SessionType('playback')
SessionType.download = SessionType('download')
