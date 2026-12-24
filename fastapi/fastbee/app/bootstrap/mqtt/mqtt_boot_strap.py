"""com.fastbee.bootstrap.mqtt.MQTTBootStrap (springboot/fastbee-server/boot-strap/src/main/java/com/fastbee/bootstrap/mqtt/MQTTBootStrap.java):
MQTT-BROKER启动.  The @ConfigurationProperties("server.broker") fields, and the two Server
beans the @Bean methods build — mqttBroker and webSocket — whose initMethod start / destroyMethod
stop run with the application.  The listening port is the FASTBEE_BROKER_LISTEN_PORT /
FASTBEE_BROKER_WS_LISTEN_PORT environment value where tools/candidate.sh sets one; the
configured server.broker.port and websocket-port stay what the endpoints answer."""

from __future__ import annotations

import logging
import os

from fastbee.app.common.enums.server_type import ServerType
from fastbee.app.server.config.netty_config import NettyConfig
from fastbee.settings import settings
from fastbee.web import container

log = logging.getLogger("fastbee.MQTTBootStrap")


class MQTTBootStrap:
    def __init__(self) -> None:
        # @Autowired private MqttServer mqttServer
        self.mqttServer = container.bean("com.fastbee.mqtt.server.MqttServer")  # noqa: N815
        # @Autowired private WebSocketServer webSocketServer
        self.webSocketServer = container.bean("com.fastbee.mqtt.server.WebSocketServer")  # noqa: N815
        # @ConfigurationProperties(value = "server.broker")
        self.brokerNode = settings.get("server.broker.broker-node", "node1")  # noqa: N815
        self.port = int(settings.get("server.broker.port", 1884))
        self.keepAlive = int(settings.get("server.broker.keep-alive", 70))  # noqa: N815
        self.websocketPort = int(settings.get("server.broker.websocket-port", 8083))  # noqa: N815
        self.websocketPath = settings.get("server.broker.websocket-path", "/mqtt")  # noqa: N815

    # /** 启动mqttBroker @return server */
    def mqttBroker(self):  # noqa: N802
        return (
            NettyConfig.custom()
            .setIdleStateTime(0, 0, self.keepAlive)
            .setName(ServerType.MQTT.des)
            .setType(ServerType.MQTT)
            .setPort(self._listen_port())
            .setServer(self.mqttServer)
            .build()
        )

    # @Bean(initMethod = "start", destroyMethod = "stop") public Server webSocket()
    def webSocket(self):  # noqa: N802
        return (
            NettyConfig.custom()
            .setIdleStateTime(0, 0, self.keepAlive)
            .setName(ServerType.WEBSOCKET.des)
            .setType(ServerType.WEBSOCKET)
            .setPort(self._listen_ws_port())
            .setServer(self.webSocketServer)
            .build()
        )

    def _listen_port(self) -> int:
        """The replica-only configuration surface: the port the listener binds, where the
        environment names another one than server.broker.port."""
        return int(os.environ.get("FASTBEE_BROKER_LISTEN_PORT", self.port))

    def _listen_ws_port(self) -> int:
        return int(os.environ.get("FASTBEE_BROKER_WS_LISTEN_PORT", self.websocketPort))

    async def start(self) -> None:
        """The two @Bean servers starting with the application: mqttBroker() first, webSocket()
        second, the @Order(10) configuration position."""
        await self.mqttBroker().start()
        await self.webSocket().start()

    async def stop(self) -> None:
        await self.mqttServer.stop()
        await self.webSocketServer.stop()
