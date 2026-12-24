"""com.fastbee.mqtt.acl.MqttAccessControl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/acl/MqttAccessControl.java):
Reuse the platform's owner, tenant and shared-model permissions, with live login state.  The
device principal passes every check here — device access is decided at authentication."""

from __future__ import annotations

import re
from typing import Any

from fastbee.app.common.enums.topic_type import TopicType
from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import JavaError

# TopicType.values() filtered to type != 0, their suffixes
SERVER_PUBLISH_SUFFIXES = {
    getattr(TopicType, name).topicSuffix
    for name in TopicType.__constants__
    if getattr(TopicType, name).type != 0
}


class MqttAccessControl:
    def __init__(self) -> None:
        self.authService = container.bean("com.fastbee.mqtt.auth.AuthService")  # noqa: N815
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")  # noqa: N815
        self.deviceUserMapper = container.bean("com.fastbee.iot.mapper.DeviceUserMapper")  # noqa: N815
        # @Value("${fastbee.mqtt.server-extra-publish-topics:}")
        self.extraServerPublishTopics = exactTopics(  # noqa: N815
            str(settings.get("fastbee.mqtt.server-extra-publish-topics") or "")
        )
        # @Value("${fastbee.mqtt.server-extra-subscribe-topics:}")
        self.extraServerSubscribeTopics = exactTopics(  # noqa: N815
            str(settings.get("fastbee.mqtt.server-extra-subscribe-topics") or "")
        )

    def canPublish(self, principal: Any, topic: str, payload: str | None = None) -> bool:  # noqa: N802
        return self.allowed(principal, topic, payload, False)

    def canSubscribe(self, principal: Any, topic: str) -> bool:  # noqa: N802
        return self.allowed(principal, topic, None, True)

    def allowed(self, principal: Any, topic: str | None, payload: str | None, subscribe: bool) -> bool:
        from fastbee.app.common.core.domain.model.mqtt_client_principal import ClientType

        if principal is None or principal.clientType is None:
            return False
        if principal.clientType == ClientType.SERVER:
            return self.serverAllowed(topic, subscribe)
        if not principal.web:
            return True
        try:
            user = self.authService.currentWebUser(principal)
            if user is None or topic is None:
                return False
            if user.admin:
                return subscribe or ("#" not in topic and "+" not in topic)
            parts = _split_keep_trailing(topic)
            if (
                len(parts) < 4
                or parts[0] != ""
                or parts[1] == ""
                or parts[2] == ""
                or "+" in parts[1]
                or "#" in parts[1]
                or "+" in parts[2]
                or "#" in parts[2]
            ):
                return False
            if not subscribe and ("+" in topic or "#" in topic):
                return False
            device = self.deviceMapper.selectDeviceBySerialNumber(parts[2])
            if device is None or str(device.productId) != parts[1]:
                return False
            if _equals(device.userId, user.userId):
                return True
            if _equals(device.tenantId, user.userId) and user.roles is not None and any(
                "tenant" == role.roleKey for role in user.roles
            ):
                return True
            share = self.deviceUserMapper.selectDeviceUserByDeviceIdAndUserId(device.deviceId, user.userId)
            if share is None or "2" == share.delFlag:
                return False
            if _equals(share.isOwner, 1):
                return True
            # Viewing a shared device retains its established subscription behavior.
            if subscribe:
                return True
            permissions: set[str] = set()
            if share.perms is not None:
                for p in share.perms.split(","):
                    permissions.add(p.strip())
            suffix = "/".join(parts[3:])
            if "monitor/get" == suffix:
                return "monitor" in permissions
            if "property/get" != suffix and "function/get" != suffix:
                return False
            if payload is None:
                return False
            body = _json_parse(payload)
            values = body if isinstance(body, list) else [body]
            if not values:
                return False
            for value in values:
                if not isinstance(value, dict):
                    return False
                identifier = value.get("id")
                if identifier is None or identifier not in permissions:
                    return False
            return True
        except Exception:  # noqa: BLE001 -- catch (RuntimeException e)
            # Malformed topics, revoked state or unavailable authorization storage must fail closed.
            return False

    def serverAllowed(self, topic: str | None, subscribe: bool) -> bool:  # noqa: N802
        if topic is None or "#" in topic or "+" in topic or "\0" in topic:
            return False
        # The embedded broker processes device reports itself. Its platform client doesn't subscribe to them.
        if subscribe:
            return topic in self.extraServerSubscribeTopics
        if topic in self.extraServerPublishTopics:
            return True
        parts = topic.split("/", 3)
        if len(parts) != 4 or parts[0] != "" or parts[2] == "" or not _NUMERIC.fullmatch(parts[1]):
            return False
        return "/" + parts[3] in SERVER_PUBLISH_SUFFIXES


_NUMERIC = re.compile(r"[0-9]+")


def exactTopics(topics: str) -> set[str]:
    """@Value topics split on the comma, the empties dropped, a wildcard rejected."""
    out = set()
    for topic in topics.split(","):
        topic = topic.strip()
        if not topic:
            continue
        if "#" in topic or "+" in topic or "\0" in topic:
            raise JavaError("Extra server MQTT topics must be exact topic names", "java.lang.IllegalArgumentException")
        out.add(topic)
    return out


def _split_keep_trailing(topic: str) -> list[str]:
    """String.split(\"/\", -1): empty trailing segments stay, empty leading stay."""
    return topic.split("/")


def _equals(left, right) -> bool:
    """Objects.equals of boxed numbers: a Long and an int compare by value, null-safe."""
    if left is None or right is None:
        return left is None and right is None
    return int(left) == int(right)


def _json_parse(payload: str):
    """com.alibaba.fastjson2.JSON.parse: an object or an array tree."""
    import fastbee.fastjson as fastjson

    return fastjson.loads(payload)
