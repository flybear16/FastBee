"""The io.netty.channel stand-in of the runtime: Channel, ChannelHandlerContext and the
completed ChannelFuture.  A channel wraps one asyncio transport; writes encode the message
through the ported MqttEncoder (the pipeline's encoder step) and hop onto the event loop with
``call_soon_threadsafe``, because a handler thread — the business calls run there — may write
to a connection of another loop turn, like Netty's worker threads do."""

from __future__ import annotations

import asyncio
import logging
import socket
from typing import Any

from fastbee.app.mqtt.codec.mqtt_encoder import doEncode
from fastbee.web.jackson import Field, JavaBean

log = logging.getLogger("fastbee.mqtt.channel")


class InetSocketAddress:
    """java.net.InetSocketAddress as the handlers read it: the host string and the port."""

    def __init__(self, host: str, port: int) -> None:
        self._host = host
        self._port = port

    def getAddress(self) -> "InetAddress":  # noqa: N802
        return InetAddress(self._host)

    def getHostString(self) -> str:  # noqa: N802
        return self._host

    def getPort(self) -> int:  # noqa: N802
        return self._port

    def __repr__(self) -> str:
        return f"{self._host}:{self._port}"


class InetAddress:
    """java.net.InetAddress: only what getHostAddress() answers."""

    def __init__(self, host: str) -> None:
        self._host = host

    def getHostAddress(self) -> str:  # noqa: N802
        return self._host

    def getHostName(self) -> str:  # noqa: N802
        return self._host


class ChannelFuture:
    """A write that already went out: isSuccess answers whether the transport took it."""

    def __init__(self, cause: Exception | None = None) -> None:
        self.cause = cause

    def addListener(self, listener) -> "ChannelFuture":
        try:
            listener(self)
        except Exception:  # noqa: BLE001 -- a listener error must not reach the writer
            log.exception("write listener failed")
        return self

    def isSuccess(self) -> bool:  # noqa: N802
        return self.cause is None


class Channel:
    """io.netty.channel.Channel of one connection: the attributes (session, clientId, the
    codec's version), the remote address, and the writes."""

    def __init__(self, loop: asyncio.AbstractEventLoop, transport: Any, peer: InetSocketAddress) -> None:
        self.loop = loop
        self._transport = transport
        self.attrs: dict[str, Any] = {}
        self._peer = peer
        self.closed = False

    def attr(self, key: str, value: Any | None = None) -> Any:
        """The AttributeKey read and write of AttributeUtils and MqttCodecUtil."""
        if value is not None:
            self.attrs[key] = value
        return self.attrs.get(key)

    def remoteAddress(self) -> InetSocketAddress:  # noqa: N802
        return self._peer

    def isActive(self) -> bool:  # noqa: N802
        return not self.closed

    def writeAndFlush(self, message: Any) -> ChannelFuture:  # noqa: N802
        """The pipeline tail's write: MqttEncoder doEncode, then the bytes on the loop."""
        if self.closed:
            return ChannelFuture(Exception("closed"))
        try:
            data = doEncode(self, message)
        except Exception as error:  # noqa: BLE001 -- netty fails the future with the encoder's exception
            log.error("=>编码消息失败 %s", error)
            return ChannelFuture(error)
        self._transport_write(data)
        return ChannelFuture()

    def write(self, message: Any) -> ChannelFuture:  # noqa: N802
        """ctx.write(msg) without a flush: nothing the broker does ever observes the
        unflushed state, so this writes like writeAndFlush."""
        return self.writeAndFlush(message)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.loop.call_soon_threadsafe(self._close_transport)

    def _transport_write(self, data: bytes) -> None:
        try:
            self.loop.call_soon_threadsafe(self._do_write, data)
        except RuntimeError:  # the loop is gone: the application is shutting down
            self.closed = True

    def _do_write(self, data: bytes) -> None:
        if self._transport is not None:
            self._transport.write(data)

    def _close_transport(self) -> None:
        try:
            if self._transport is not None:
                self._transport.close()
        except RuntimeError:
            pass


def peer_address(peername: tuple[str, int] | None) -> InetSocketAddress:
    """The InetSocketAddress of a socket peername; unknown when the socket is gone."""
    if not peername:
        return InetSocketAddress("unknown", 0)
    host = peername[0]
    try:
        info = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        if info:
            # socketAddress.getAddress().getHostAddress(): the textual address it was built with
            host = peername[0]
    except OSError:
        pass
    return InetSocketAddress(peername[0], peername[1])


class ChannelHandlerContext(JavaBean):
    """io.netty.channel.ChannelHandlerContext: everything the Java code calls on ctx — the
    writes, the close, and the channel.  Jackson serializes the real netty context as
    {"removed": false}, the one bean getter DefaultChannelHandlerContext has."""

    __java_name__ = "io.netty.channel.ChannelHandlerContext"

    __fields__ = (
        Field('removed', 'boolean', False, 'removed', derived=True),
    )

    def __init__(self, channel: Channel) -> None:
        super().__init__()
        self._channel = channel

    def channel(self) -> Channel:  # noqa: N802
        return self._channel

    def writeAndFlush(self, message: Any) -> ChannelFuture:  # noqa: N802
        return self._channel.writeAndFlush(message)

    def write(self, message: Any) -> ChannelFuture:  # noqa: N802
        return self._channel.write(message)

    def close(self) -> ChannelFuture:
        self._channel.close()
        return ChannelFuture()

    @property
    def removed(self) -> bool:
        """isRemoved() of the netty context: the handler of a closed channel is torn down."""
        return self._channel.closed
