"""com.fastbee.mqtt.manager.WillMessageManager (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/WillMessageManager.java):
stores a client's will message.  pop has no caller anywhere in the Java backend, so a stored
will is never published — dead code the port keeps."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("fastbee.WillMessageManager")

# Java's static ConcurrentHashMap
map: dict[str, Any] = {}


class WillMessageManager:

    @staticmethod
    def push(message) -> None:  # noqa: N802
        map[message.clientId] = message

    @staticmethod
    def pop(clientId: str) -> None:  # noqa: N802
        try:
            message = map.get(clientId)
            if message is None:
                return
            from fastbee.app.mqtt.manager.client_manager import ClientManager

            ClientManager.pubTopic(message.message)
        except Exception as e:  # noqa: BLE001
            log.error("=>发送客户端[%s],遗嘱消息异常", str(e), exc_info=e)
