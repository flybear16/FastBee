"""The gateway-boot package's bean assembly: the ApplicationRunner StartBoot, its listener and
the by-type injections Spring resolves for them (IEmqxMessageProducer -> EmqxMessageProducer).
start() is the lifespan's step after the broker listens, the ApplicationRunner position."""

from __future__ import annotations

from fastbee.web import container


def wire(cache=None) -> None:
    # @Resource private RedisCache redisCache: the cache the application built
    if cache is not None:
        container.register("com.fastbee.common.core.redis.RedisCache", cache)
    # @Resource private IEmqxMessageProducer emqxMessageSerice: injected by type, the only
    # implementation the application builds
    container.register(
        "com.fastbee.mqttclient.IEmqxMessageProducer",
        container.bean("com.fastbee.mq.redischannel.producer.EmqxMessageProducer"),
    )
    container.bean("com.fastbee.gateway.boot.start.subscribeCallback")
    container.bean("com.fastbee.mq.redischannel.listen.DeviceOtherListen")
    container.bean("com.fastbee.mqttclient.PubMqttClient")
    container.bean("com.fastbee.gateway.boot.start.StartBoot")


async def start() -> None:
    """StartBoot.run(ApplicationArguments), order 2 of the ApplicationRunners: the uplink queue
    consumer, the listener, then the client's connect.  The runner blocks until the CONNACK
    arrived — on a worker thread, the way the pipeline's business runs: the event loop stays
    free to carry the CONNACK back, and serving begins with the client connected, where Java
    serves while the runner still sleeps in its 20 s loop."""
    import asyncio

    await asyncio.to_thread(container.bean("com.fastbee.gateway.boot.start.StartBoot").run)
