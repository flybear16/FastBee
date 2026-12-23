"""com.fastbee.sip.enums.Direct (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/enums/Direct.java)."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum


class Direct(JavaEnum):
    __java_name__ = "com.fastbee.sip.enums.Direct"
    __constants__ = ('UP', 'DOWN', 'LEFT', 'RIGHT', 'ZOOM_IN', 'ZOOM_OUT', 'STOP')

    UP = 'UP'
    DOWN = 'DOWN'
    LEFT = 'LEFT'
    RIGHT = 'RIGHT'
    ZOOM_IN = 'ZOOM_IN'
    ZOOM_OUT = 'ZOOM_OUT'
    STOP = 'STOP'

Direct.UP = Direct('UP')
Direct.DOWN = Direct('DOWN')
Direct.LEFT = Direct('LEFT')
Direct.RIGHT = Direct('RIGHT')
Direct.ZOOM_IN = Direct('ZOOM_IN')
Direct.ZOOM_OUT = Direct('ZOOM_OUT')
Direct.STOP = Direct('STOP')
