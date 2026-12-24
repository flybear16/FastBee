"""The Netty pipeline of the broker's two listeners, as one per-connection object: the
IdleStateHandler's all-idle event, the MqttDecoder feed, and the MqttMessageAdapter tail
(decode failures log and discard, one packet's business finishes before the next is read —
the event loop's ordering, run on worker threads by the connection loop)."""

from __future__ import annotations

import asyncio
import logging
import time

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_decoder import MqttDecoder
from fastbee.app.mqtt.server.channel import Channel, ChannelHandlerContext

log = logging.getLogger("fastbee.mqtt.pipeline")


class IdleStateEvent:
    """io.netty.handler.timeout.IdleStateEvent: the state the user event carries."""

    ALL_IDLE = "ALL_IDLE"  # noqa: N815
    READER_IDLE = "READER_IDLE"  # noqa: N815
    WRITER_IDLE = "WRITER_IDLE"  # noqa: N815

    def __init__(self, state: str) -> None:
        self.state = state


class Pipeline:
    """The pipeline of one connection: IdleStateHandler -> MqttDecoder -> MqttEncoder (on the
    channel writes) -> MqttMessageAdapter."""

    def __init__(self, adapter, channel: Channel, decoder: MqttDecoder, idle_seconds: int) -> None:
        self.adapter = adapter
        self.channel = channel
        self.decoder = decoder
        self.idle_seconds = idle_seconds
        self.context = ChannelHandlerContext(channel)
        self.last_read = time.monotonic()
        self.last_write = self.last_read  # IdleStateHandler counts a write as activity too
        self.idle_fired = False

    def note_write(self) -> None:
        """The channel wrote something: the all-idle timer restarts."""
        self.last_write = time.monotonic()

    async def run_reader(self, reader: asyncio.StreamReader) -> None:
        """channelRead of the transport: decode, then handle each message on a worker thread,
        one after another, like the worker thread's ordered loop."""
        while not self.channel.closed:
            data = await reader.read(65536)
            if not data:
                # The peer closed the socket: netty has no channelInactive in this broker, so
                # nothing happens — no removal, no offline side effects, no will.
                return
            self.last_read = time.monotonic()
            try:
                messages = self.decoder.feed(self.channel, data)
            except Exception:  # noqa: BLE001 -- a decoder bug must not kill the loop
                log.exception("=>mqtt decode failed")
                continue
            for message in messages:
                await asyncio.to_thread(self._channel_read, message)

    def _channel_read(self, message) -> None:
        """MqttMessageAdapter.channelRead0(context, message), the pipeline tail."""
        try:
            self.adapter.channelRead0(self.context, message)
        except Exception as e:  # noqa: BLE001 -- catch (Exception e)
            log.error("=>数据进栈异常", exc_info=e)

    def _exception_caught(self, cause: Exception) -> None:
        """MqttMessageAdapter.exceptionCaught: log only; the connection stays open and the
        decoder's BAD_MESSAGE state discards everything that follows."""
        log.error("=>mqtt连接异常", exc_info=cause)

    def user_event_triggered(self, event: IdleStateEvent) -> None:
        """MqttMessageAdapter.userEventTriggered: the idle log and the channel close."""
        socketAddress = self.channel.remoteAddress()  # noqa: N806
        host = socketAddress.getAddress().getHostAddress()
        port = socketAddress.getPort()
        clientId = AttributeUtils.getClientId(self.channel)
        if isinstance(event, IdleStateEvent) and event.state in (
            IdleStateEvent.ALL_IDLE,
            IdleStateEvent.READER_IDLE,
            IdleStateEvent.WRITER_IDLE,
        ):
            log.error("客户端id[%s] 客户端[%s]port:[%s]心跳超时!", clientId, host, port)
            # /*关闭通道*/
            self.context.close()

    async def monitor_idle(self) -> None:
        """IdleStateHandler(0, 0, keepAlive): the all-idle event of this connection."""
        while not self.channel.closed:
            await asyncio.sleep(1)
            idle_for = min(time.monotonic() - self.last_read, time.monotonic() - self.last_write)
            if idle_for >= self.idle_seconds:
                # netty fires the event on the worker thread
                await asyncio.to_thread(self.user_event_triggered, IdleStateEvent(IdleStateEvent.ALL_IDLE))
                self.idle_fired = True
