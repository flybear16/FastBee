"""com.fastbee.mqtt.manager.ClientManager (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/ClientManager.java):
the clientId -> subscribed topics map the client list reads.  The broker phase writes it; until
then it stays empty."""

from __future__ import annotations

# ConcurrentHashMap<String, Map<String, Boolean>> clientTopicMap: one entry per client, the
# topics it subscribed to with the retain flag of each.
clientTopicMap: dict[str, dict[str, bool]] = {}
