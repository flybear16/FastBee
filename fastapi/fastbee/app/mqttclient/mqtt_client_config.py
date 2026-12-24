"""com.fastbee.mqttclient.MqttClientConfig (springboot/fastbee-plugs/fastbee-mqtt-client/src/main/java/com/fastbee/mqttclient/MqttClientConfig.java):
mqtt配置信息.  The @Value fields read the configuration in __init__, the @PostConstruct
initialize() runs there too, and the platform's own MQTT client is built in the broker phase:
until then nothing connects."""

from __future__ import annotations

import base64
import hmac
import secrets

from fastbee.app.common.utils.uuid.id_utils import randomUUID
from fastbee.settings import settings
from fastbee.web.errors import JavaError


def _secret_matches(expected: str | None, supplied: str | None) -> bool:
    """MessageDigest.isEqual over the UTF-8 bytes, Java's constant-time comparison."""
    return (
        expected is not None
        and expected != ""
        and supplied is not None
        and hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8"))
    )


class MqttClientConfig:
    def __init__(self) -> None:
        self.username: str | None = settings.get("fastbee.mqtt.server-username", "fastbee-server")
        self.password: str | None = settings.get("fastbee.mqtt.server-password", "")
        self.callbackToken: str | None = settings.get("fastbee.mqtt.callback-token", "")  # noqa: N815
        self.webhookToken: str | None = settings.get("fastbee.mqtt.webhook-token", "")  # noqa: N815
        self.port: int | None = int(settings.get("server.broker.port"))
        self.hostUrl: str | None = None  # noqa: N815
        self.clientId: str | None = None  # noqa: N815
        self.defaultTopic: str | None = None  # noqa: N815
        self.timeout: int = 0
        self.keepalive: int = 0
        self.clearSession: bool = False  # noqa: N815
        self.isShared: bool = False  # noqa: N815
        self.isSharedGroup: bool = False  # noqa: N815
        self.enabled: bool | None = None  # noqa: N815
        self.initialize()  # @PostConstruct

    def initialize(self) -> None:
        MIN_SECRET_LENGTH = 32  # noqa: N806
        if self.username is None or self.username.strip() == "":
            raise JavaError("fastbee.mqtt.server-username must be set", "java.lang.IllegalStateException")
        if self.password is None or self.password == "":
            secret = secrets.token_bytes(32)
            self.password = base64.urlsafe_b64encode(secret).rstrip(b"=").decode("utf-8")
        elif len(self.password.strip()) < MIN_SECRET_LENGTH:
            raise JavaError(
                "fastbee.mqtt.server-password must be at least 32 characters",
                "java.lang.IllegalStateException",
            )
        if (
            self.callbackToken is not None
            and self.callbackToken != ""
            and (
                len(self.callbackToken.strip()) < MIN_SECRET_LENGTH
                or _secret_matches(self.password, self.callbackToken)
            )
        ):
            raise JavaError(
                "fastbee.mqtt.callback-token must be at least 32 characters and different from the server password",
                "java.lang.IllegalStateException",
            )
        if (
            self.webhookToken is not None
            and self.webhookToken != ""
            and (
                len(self.webhookToken.strip()) < MIN_SECRET_LENGTH
                or _secret_matches(self.password, self.webhookToken)
                or _secret_matches(self.callbackToken, self.webhookToken)
            )
        ):
            raise JavaError(
                "fastbee.mqtt.webhook-token must be at least 32 characters and different from the server password and callback token",
                "java.lang.IllegalStateException",
            )
        self.hostUrl = "tcp://127.0.0.1:" + str(self.port)
        self.clientId = randomUUID()
        self.defaultTopic = "test"
        self.timeout = 30
        self.keepalive = 30
        self.clearSession = True
        self.enabled = True

    def matchesServerCredentials(self, username: str, password: str) -> bool:  # noqa: N802
        return (
            self.username is not None
            and self.username == username
            and _secret_matches(self.password, password)
        )

    def isTrustedCallback(self, token: str | None) -> bool:  # noqa: N802
        return _secret_matches(self.callbackToken, token)

    def isTrustedWebhook(self, token: str | None) -> bool:  # noqa: N802
        return _secret_matches(self.webhookToken, token)
