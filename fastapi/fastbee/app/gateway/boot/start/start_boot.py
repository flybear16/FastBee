"""com.fastbee.gateway.boot.start.StartBoot (springboot/fastbee-gateway/gateway-boot/src/main/java/com/fastbee/gateway/boot/start/StartBoot.java):
启动类, the ApplicationRunner of order 2: the uplink queue's consumer and the platform's own
MQTT client.  Spring runs it once the context is ready — after the boot-strap's
SmartLifecycle servers listen — which in the port is the lifespan's step after start_broker."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.StartBoot")


class StartBoot:
    def __init__(self) -> None:
        self.mqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")  # noqa: N815
        self.otherListen = container.bean("com.fastbee.mq.redischannel.listen.DeviceOtherListen")  # noqa: N815
        self.subscribeCallback = container.bean("com.fastbee.gateway.boot.start.subscribeCallback")

    def run(self, args=None) -> None:
        try:
            self.otherListen.listen()
            # /*启动内部客户端,用来下发客户端服务*/
            self.mqttClient.setListener(self.subscribeCallback)
            self.mqttClient.initialize()
            log.info("=>设备监听队列启动成功")
        except Exception as e:  # noqa: BLE001
            log.error("=>客户端启动失败:%s", str(e), exc_info=e)
