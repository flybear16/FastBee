"""com.fastbee.iot.security.MqttDeviceAuthLimiter (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/security/MqttDeviceAuthLimiter.java):
Limits failed device logins without blocking a product for clients at other addresses.

The counters are plain strings (Java writes them with a StringRedisTemplate), one per address
and product hash plus one per address and product, INCR'd by a Lua script that sets the window's
EXPIRE on the first increment."""

from __future__ import annotations

import hashlib

from fastbee.app.common.utils.gateway.guava_net import forString, isInetAddress, toAddrString
from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import JavaError
from fastbee.web.text import java_str

# The DefaultRedisScript<Long> RECORD_FAILURE: one INCR per key, an EXPIRE on the first.
RECORD_FAILURE = (
    "for i = 1, #KEYS do "
    "local failures = redis.call('INCR', KEYS[i]); "
    "if failures == 1 then redis.call('EXPIRE', KEYS[i], ARGV[1]); end "
    "end; return 1"
)


class MqttDeviceAuthLimiter:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # the StringRedisTemplate
        self.deviceMaxFailures = int(settings.get("fastbee.mqtt.device-auth.max-failures", 10))
        self.productMaxFailures = int(settings.get("fastbee.mqtt.device-auth.source-product-max-failures", 100))
        self.windowSeconds = int(settings.get("fastbee.mqtt.device-auth.window-seconds", 60))
        if self.deviceMaxFailures < 1 or self.productMaxFailures < self.deviceMaxFailures or self.windowSeconds < 1:
            raise JavaError("Invalid MQTT device authentication limits", "java.lang.IllegalArgumentException")

    def failureKeys(self, peer: str | None, productId: int | None, serialNumber: str | None) -> list[str]:  # noqa: N802, A002
        # Both counters share a slot when Redis Cluster is used.
        scope = "mqtt:auth:fail:{" + _normalize_peer(peer) + "/" + java_str(productId) + "}:"
        serialHash = hashlib.sha256(serialNumber.encode("utf-8")).hexdigest()  # a null hashString dereferences  # noqa: N806
        return [scope + "device:" + serialHash, scope + "product"]

    def isBlocked(self, keys: list[str]) -> bool:  # noqa: N802
        client = self.redisCache.redisTemplate
        counts = client.mget(keys)
        if counts is None or len(counts) != len(keys):
            raise JavaError("Cannot read MQTT device authentication limits")
        return _at_limit(counts[0], self.deviceMaxFailures) or _at_limit(counts[1], self.productMaxFailures)

    def recordFailure(self, keys: list[str]) -> None:  # noqa: N802
        self.redisCache.redisTemplate.eval(RECORD_FAILURE, len(keys), *keys, str(self.windowSeconds))


def _at_limit(raw, limit: int) -> bool:
    if raw is None:
        return False
    text = raw.decode() if isinstance(raw, bytes) else raw
    return int(text) >= limit


def _normalize_peer(peer: str | None) -> str:
    if peer is not None and len(peer) <= 64:
        address = peer.strip().split("%", 2)[0]
        if isInetAddress(address):
            return toAddrString(forString(address))
    # Older authenticated broker callbacks may omit the original MQTT peer.
    return "unknown"
