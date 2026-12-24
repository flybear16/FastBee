"""com.fastbee.mqttclient.PubMqttClient (springboot/fastbee-mqttclient/src/main/java/com/fastbee/mqttclient/PubMqttClient.java):
the publish client.  The broker does not run in this deployment yet: the publish is the
transport seam of the runtime unit, and here it logs at debug level and returns, the way the
port's HTTP layer observes nothing of it."""

from __future__ import annotations

import logging

log = logging.getLogger("fastbee.PubMqttClient")


class PubMqttClient:
    def publish(self, qos: int, retained: bool, topic: str, push_message) -> None:  # noqa: N802, A002
        """MqttClient.publish(topic, message, qos, retained): no broker is connected yet."""
        log.debug("mqtt publish (dropped, no broker yet) topic=%s qos=%s", topic, qos)
