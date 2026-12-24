"""com.fastbee.server.Server (springboot/fastbee-server/iot-server-core/src/main/java/com/fastbee/server/Server.java):
基础服务器启动类.  The bind of the Java bootstrap runs on the asyncio loop this application
already runs on, so start() is a coroutine here; the bind failure logs and leaves isRunning
false, exactly as the failed ChannelFuture does in Java."""

from __future__ import annotations

import abc
import logging

log = logging.getLogger("fastbee.server")

ServerBootstrap = None  # the Java class builds a Netty ServerBootstrap; here initialize() binds


class Server(abc.ABC):
    def __init__(self, config=None) -> None:
        self.isRunning = False
        self.config = config

    # /*初始化方法*/
    @abc.abstractmethod
    async def initialize(self): ...

    async def start(self) -> bool:
        if self.isRunning:
            log.warn("=>服务:%s,在端口:%s,已经运行", self.config.name, self.config.port)
            return self.isRunning
        try:
            await self.initialize()
            self.isRunning = True
            log.info("=>服务:%s,在端口:%s,启动成功！", self.config.name, self.config.port)
            return self.isRunning
        except Exception as cause:  # noqa: BLE001 -- the failed bind future's cause
            self.isRunning = False
            log.error("服务启动失败", exc_info=cause)
            return self.isRunning

    async def stop(self) -> None:
        self.isRunning = False
        await self.shutdown()
        log.warn("=>服务:%s,在端口:%s,已经停止！", self.config.name, self.config.port)

    async def shutdown(self) -> None:
        """bossGroup/workerGroup/businessService shutdownGracefully."""
        return None
