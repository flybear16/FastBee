"""com.fastbee.mqtt.server.WebSocketServer (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/server/WebSocketServer.java):
the MQTT-over-WebSocket listener on ``/mqtt``: subprotocols mqtt, mqttv3.1, mqttv3.1.1 and
mqttv5.0, 65536-byte frames, then the same pipeline — WebSocketMqttCodec -> MqttDecoder(the
8092 default) -> MqttEncoder -> MqttMessageAdapter."""

from __future__ import annotations

import asyncio
import logging

from fastbee.app.mqtt.codec.mqtt_decoder import MqttDecoder
from fastbee.app.mqtt.server.channel import Channel, peer_address
from fastbee.app.mqtt.server.channel_pipeline import Pipeline
from fastbee.app.mqtt.server.mqtt_server import _connection
from fastbee.app.server.server import Server

log = logging.getLogger("fastbee.WebSocketServer")

# new WebSocketServerProtocolHandler("/mqtt", "mqtt,mqttv3.1,mqttv3.1.1,mqttv5.0", true, 65536)
WEBSOCKET_PATH = "/mqtt"  # noqa: N806
SUBPROTOCOLS = ("mqtt", "mqttv3.1", "mqttv3.1.1", "mqttv5.0")  # noqa: N806
MAX_FRAME_SIZE = 65536  # noqa: N806


class WebSocketServer(Server):
    def __init__(self) -> None:
        super().__init__()
        from fastbee.web import container

        # @Autowired private WebSocketMqttCodec webSocketMqttCodec
        self.webSocketMqttCodec = container.bean("com.fastbee.mqtt.codec.WebSocketMqttCodec")  # noqa: N815
        # @Autowired private MqttMessageAdapter mqttMessageAdapter
        self.mqttMessageAdapter = container.bean("com.fastbee.mqtt.handler.adapter.MqttMessageAdapter")  # noqa: N815
        self._server = None

    async def initialize(self) -> None:  # noqa: N802 -- the bind of the bootstrap
        from websockets.asyncio.server import serve

        self._server = await serve(
            self._on_connection,
            "0.0.0.0",
            self.config.port,
            subprotocols=list(SUBPROTOCOLS),
            max_size=MAX_FRAME_SIZE,
            compression=None,  # HttpContentCompressor applies to the HTTP responses, not the frames
            ping_interval=None,  # the keep-alive is the IdleStateHandler's 70 s all-idle, not RFC pings
        )

    async def shutdown(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _on_connection(self, connection) -> None:
        """initChannel of a WebSocket: only the /mqtt route upgrades."""
        request = getattr(connection, "request", None)
        path = request.path if request is not None else "/"
        if path.rstrip("/") != WEBSOCKET_PATH:
            # WebSocketServerProtocolHandler passes a foreign route on; nothing else in this
            # pipeline answers it, the connection sits until the idle close.
            await connection.wait_closed()
            return
        loop = asyncio.get_running_loop()
        peer = connection.remote_address
        channel = Channel(
            loop,
            _WebSocketTransport(connection, self.webSocketMqttCodec, loop),
            peer_address(peer),
        )
        pipeline = Pipeline(
            self.mqttMessageAdapter,
            channel,
            MqttDecoder(),  # the default constructor: 8092 bytes, 23 client id
            self.config.allIdleTime,
        )
        reader = _FrameReader(connection, self.webSocketMqttCodec)
        await _connection(pipeline, reader)


class _WebSocketTransport:
    """The write side of a ws connection: bytes in, one binary frame out.  The websockets
    connection is not thread-safe, so the send runs as a task on the loop thread — the
    call_soon_threadsafe of Channel already lands there."""

    def __init__(self, connection, codec, loop) -> None:
        self._connection = connection
        self._codec = codec
        self._loop = loop

    def write(self, data: bytes) -> None:
        frame = self._codec.encode(data)
        self._loop.create_task(self._connection.send(frame, text=False))

    def close(self) -> None:
        self._loop.create_task(self._connection.close())


class _FrameReader:
    """The read side the pipeline's run_reader reads from: every binary frame's MQTT bytes."""

    def __init__(self, connection, codec) -> None:
        self._connection = connection
        self._codec = codec

    async def read(self, size: int) -> bytes:  # noqa: N803, A002
        from websockets.exceptions import ConnectionClosed

        try:
            message = await self._connection.recv()
        except ConnectionClosed:
            return b""
        return self._codec.decode(message)
