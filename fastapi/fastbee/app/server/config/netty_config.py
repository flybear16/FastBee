"""com.fastbee.server.config.NettyConfig (springboot/fastbee-server/iot-server-core/src/main/java/com/fastbee/server/config/NettyConfig.java):
基础配置类, the Builder MQTTBootStrap feeds and the object that hands the Server its config.
The worker and business thread counts exist for the Netty pools; here the loop and the thread
pool of the application play those roles."""

from __future__ import annotations

import os
from typing import Any

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.web.errors import JavaError

PORT = FastBeeConstant.SERVER.PORT  # the checkNotNull texts
MAXFRAMELENGTH = FastBeeConstant.SERVER.MAXFRAMELENGTH  # noqa: N816


class NettyConfig:
    def __init__(
        self,
        workerGroup: int,  # noqa: N803
        businessGroup: int,  # noqa: N803
        readerIdleTime: int,  # noqa: N803
        writerIdleTime: int,  # noqa: N803
        allIdleTime: int,  # noqa: N803
        port: int | None,  # noqa: N803
        maxFrameLength: int | None,  # noqa: N803
        lengthField,
        delimiters,
        decoder,
        encoder,
        handlerMapping,
        handlerInterceptor,
        sessionManager,
        type,  # noqa: N803, A002
        name: str | None,  # noqa: N803
        server,  # noqa: N803, A002
    ) -> None:
        # /*校验值是否正确*/
        if port is None:
            raise JavaError(PORT, "java.lang.NullPointerException")  # ObjectUtil.checkNotNull
        if port <= 0:
            raise JavaError(f"{PORT}: {port} (expected: > 0)")  # ObjectUtil.checkPositive

        self.workerCore = workerGroup if workerGroup > 0 else (os.cpu_count() or 1) + 2  # noqa: N806
        self.businessCore = (  # noqa: N806
            businessGroup if businessGroup > 0 else max(1, (os.cpu_count() or 1) >> 1)
        )
        self.readerIdleTime = readerIdleTime
        self.writerIdleTime = writerIdleTime
        self.allIdleTime = allIdleTime
        self.port = port
        self.maxFrameLength = maxFrameLength
        self.lengthField = lengthField
        self.delimiters = delimiters
        self.decoder = decoder
        self.encoder = encoder
        self.handlerMapping = handlerMapping
        self.handlerInterceptor = handlerInterceptor
        self.sessionManager = sessionManager if sessionManager is not None else _new_session_manager()
        self.type = type

        self.server: Any = None
        self.name: str = ""
        if str(type) in ("MQTT", "WEBSOCKET"):
            self.name = name if name is not None else "MQTT"
            self.server = server
            self.server.config = self

    def build(self) -> Any:
        return self.server

    @staticmethod
    def custom() -> "Builder":
        return Builder()


def _new_session_manager():
    """sessionManager != null ? sessionManager : new SessionManager()."""
    from fastbee.app.base.session.session_manager import SessionManager

    return SessionManager()


class Builder:
    def __init__(self) -> None:
        self.workerCore = 0
        self.businessCore = 0
        self.readerIdleTime = 240
        self.writerIdleTime = 0
        self.allIdleTime = 0
        self.port: int | None = None
        self.maxFrameLength: int | None = None
        self.lengthField = None
        self.delimiters = None
        self.decoder = None
        self.encoder = None
        self.handlerMapping = None
        self.handlerInterceptor = None
        self.sessionManager = None
        self.type = None
        self.name = None
        self.server = None

    def setThreadGroup(self, workerCore: int, businessCore: int) -> "Builder":  # noqa: N802, N803
        self.workerCore = workerCore
        self.businessCore = businessCore
        return self

    def setIdleStateTime(self, readerIdleTime: int, writerIdleTime: int, allIdleTime: int) -> "Builder":  # noqa: N802, N803
        self.readerIdleTime = readerIdleTime
        self.writerIdleTime = writerIdleTime
        self.allIdleTime = allIdleTime
        return self

    def setPort(self, port: int | None) -> "Builder":  # noqa: N802, A002
        self.port = port
        return self

    def setServer(self, server) -> "Builder":  # noqa: N802, A002
        self.server = server
        return self

    def setMaxFrameLength(self, maxFrameLength: int | None) -> "Builder":  # noqa: N802, N803
        self.maxFrameLength = maxFrameLength
        return self

    def setLengthField(self, lengthField) -> "Builder":  # noqa: N802, A002
        self.lengthField = lengthField
        return self

    def setDelimiters(self, delimiters) -> "Builder":  # noqa: N802, A003
        self.delimiters = delimiters
        return self

    def setDecoder(self, decoder) -> "Builder":  # noqa: N802, A002
        self.decoder = decoder
        return self

    def setEncoder(self, encoder) -> "Builder":  # noqa: N802, A002
        self.encoder = encoder
        return self

    def setHandlerMapping(self, handlerMapping) -> "Builder":  # noqa: N802, N803
        self.handlerMapping = handlerMapping
        return self

    def setHandlerInterceptor(self, handlerInterceptor) -> "Builder":  # noqa: N802, N803
        self.handlerInterceptor = handlerInterceptor
        return self

    def setSessionManager(self, sessionManager) -> "Builder":  # noqa: N802, N803
        self.sessionManager = sessionManager
        return self

    def setType(self, type) -> "Builder":  # noqa: N802, A002
        self.type = type
        return self

    def setName(self, name: str) -> "Builder":  # noqa: N802, A002
        self.name = name
        return self

    def build(self):
        return NettyConfig(
            self.workerCore,
            self.businessCore,
            self.readerIdleTime,
            self.writerIdleTime,
            self.allIdleTime,
            self.port,
            self.maxFrameLength,
            self.lengthField,
            self.delimiters,
            self.decoder,
            self.encoder,
            self.handlerMapping,
            self.handlerInterceptor,
            self.sessionManager,
            self.type,
            self.name,
            self.server,
        ).build()
