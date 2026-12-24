"""com.fastbee.mqtt.server.MqttServer (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/server/MqttServer.java):
the TCP listener: the pipeline of a new socket is IdleStateHandler -> MqttDecoder(2 MB) ->
MqttEncoder -> MqttMessageAdapter."""

from __future__ import annotations

import asyncio
import logging

from fastbee.app.mqtt.codec.mqtt_constant import DEFAULT_MAX_CLIENT_ID_LENGTH
from fastbee.app.mqtt.codec.mqtt_decoder import MqttDecoder
from fastbee.app.mqtt.server.channel import Channel, peer_address
from fastbee.app.mqtt.server.channel_pipeline import Pipeline
from fastbee.app.server.server import Server

log = logging.getLogger("fastbee.MqttServer")

# MqttDecoder(1024 * 1024 * 2)
MAX_BYTES_IN_MESSAGE = 1024 * 1024 * 2  # noqa: N806


class MqttServer(Server):
    def __init__(self) -> None:
        super().__init__()
        # @Autowired private MqttMessageAdapter messageAdapter
        from fastbee.web import container

        self.messageAdapter = container.bean("com.fastbee.mqtt.handler.adapter.MqttMessageAdapter")
        self._server: asyncio.AbstractServer | None = None

    async def initialize(self) -> None:  # noqa: N802 -- the bind of the bootstrap
        self._server = await asyncio.start_server(self._on_connection, host="0.0.0.0", port=self.config.port)

    async def shutdown(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def _on_connection(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """initChannel: one pipeline per connection, its reader and its idle monitor on the
        application's loop."""
        loop = asyncio.get_running_loop()
        peername = writer.get_extra_info("peername")
        channel = Channel(loop, writer, peer_address(peername))
        pipeline = Pipeline(
            self.messageAdapter,
            channel,
            MqttDecoder(MAX_BYTES_IN_MESSAGE, DEFAULT_MAX_CLIENT_ID_LENGTH),
            self.config.allIdleTime,
        )
        loop.create_task(_connection(pipeline, reader))


async def _connection(pipeline: Pipeline, reader: asyncio.StreamReader) -> None:
    monitor = asyncio.get_running_loop().create_task(pipeline.monitor_idle())
    try:
        await pipeline.run_reader(reader)
    except (ConnectionResetError, asyncio.IncompleteReadError, OSError):
        pass  # the socket is gone; no channelInactive exists in this broker
    finally:
        monitor.cancel()
        # channelInactive: netty tears the handlers of a closed channel down, so the context
        # answers isRemoved(); nothing else happens in this broker, the session stays in the map
        pipeline.channel.close()
