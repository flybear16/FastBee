"""The mqtt-broker package's bean assembly, the package-level wire() server.py calls: the
handler beans the delegate collects, the adapter, the codec, and the two listeners behind
MQTTBootStrap.  The broker starts and stops with the application's lifespan."""

from __future__ import annotations

from fastbee.web import container

BOOTSTRAP = "com.fastbee.bootstrap.mqtt.MQTTBootStrap"

# The @Process handler beans, in the class order the Spring component scan answers them
_HANDLERS = (
    "com.fastbee.mqtt.handler.MqttConnect",
    "com.fastbee.mqtt.handler.MqttPublish",
    "com.fastbee.mqtt.handler.MqttSubscribe",
    "com.fastbee.mqtt.handler.MqttUnsubscribe",
    "com.fastbee.mqtt.handler.MqttPingreq",
    "com.fastbee.mqtt.handler.MqttDisConnect",
    "com.fastbee.mqtt.handler.MqttPubAck",
    "com.fastbee.mqtt.handler.MqttPubRec",
    "com.fastbee.mqtt.handler.MqttPubRel",
    "com.fastbee.mqtt.handler.MqttPubcomp",
)


def wire() -> None:
    """Build the broker beans once, the way the Spring context does: the handlers, the
    delegate over the List<MqttHandler>, the adapter, the listeners, the bootstrap."""
    handlers = [container.bean(name) for name in _HANDLERS]
    from fastbee.app.mqtt.handler.adapter.mqtt_message_adapter import MqttMessageAdapter
    from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttMessageDelegate

    delegate = MqttMessageDelegate(handlers)
    container.register("com.fastbee.mqtt.handler.adapter.MqttMessageDelegate", delegate)
    container.register("com.fastbee.mqtt.handler.adapter.MqttMessageAdapter", MqttMessageAdapter(delegate))
    container.bean("com.fastbee.mqtt.codec.WebSocketMqttCodec")
    container.bean("com.fastbee.mqtt.server.MqttServer")
    container.bean("com.fastbee.mqtt.server.WebSocketServer")
    container.bean(BOOTSTRAP)


async def start_broker() -> None:
    """The lifespan startup: MQTTBootStrap's two @Bean(initMethod = "start") servers."""
    await container.bean(BOOTSTRAP).start()


async def stop_broker() -> None:
    """The lifespan shutdown: the destroyMethod = "stop" of both servers."""
    await container.bean(BOOTSTRAP).stop()
