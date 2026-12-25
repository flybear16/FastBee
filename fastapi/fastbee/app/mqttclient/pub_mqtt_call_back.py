"""com.fastbee.mqttclient.PubMqttCallBack (springboot/fastbee-plugs/fastbee-mqtt-client/src/main/java/com/fastbee/mqttclient/PubMqttCallBack.java):
mqtt客户端回调.  paho-mqtt's V2 callbacks stand in for the paho-java interface: connectionLost
is the unexpected-loss branch of on_disconnect (its own 1 s retry loop), connectComplete is
on_connect, messageArrived is on_message.  The port's services are thread-bound, so a callback
that reached business code would run on a worker thread; in the embedded mode (enabled=true)
connectComplete subscribes nothing and nothing arrives, as in Java."""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("fastbee.PubMqttCallBack")


class PubMqttCallBack:
    def __init__(self) -> None:
        self.client = None  # org.eclipse.paho.client.mqttv3.MqttAsyncClient
        self.options = None  # MqttConnectOptions
        self.enabled = None
        self.listener = None  # IMqttMessageListener

    # ---- the @Data setters the client calls at createClient()

    def setClient(self, client) -> None:  # noqa: N802
        self.client = client

    def setOptions(self, options) -> None:  # noqa: N802
        self.options = options

    def setEnabled(self, enabled) -> None:  # noqa: N802
        self.enabled = enabled

    def setListener(self, listener) -> None:  # noqa: N802
        self.listener = listener

    # /** mqtt客户端连接 连接丢失后，一般在这里面进行重连 */
    def connectionLost(self, cause) -> None:  # noqa: N802
        count = 1
        will_connect = True
        while will_connect:
            try:
                time.sleep(1.0)
                log.debug("=>连接[%s]断开，尝试重连第%s次", self.client.getServerURI(), count)
                count += 1
                self.client.connect(self.options)
                log.debug("=>重连成功")
                will_connect = False
            except Exception as e:  # noqa: BLE001
                log.error("=>重连异常", exc_info=e)

    # /** 客户端订阅主题回调消息 */
    def messageArrived(self, topic, message) -> None:  # noqa: N802
        # subscribe后得到的消息会执行到这里面
        try:
            self.listener.messageArrived(topic, message)
        except Exception as e:  # noqa: BLE001
            log.warn("mqtt 订阅消息异常", exc_info=e)

    def deliveryComplete(self, token) -> None:  # noqa: N802
        pass

    # /** 监听mqtt连接消息 */
    def connectComplete(self, reconnect: bool, serverURI: str) -> None:  # noqa: N802, A002
        log.info("MQTT内部客户端已经连接!")
        print(
            " * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * *      \n"
            " *           _⚲_⚲_            ______        _     ____                   *       \n"
            " *     |   /       \\   |     |  ____|      | |   |  _ \\                  *     \n"
            " *     |  |  | ● |  |  |     | |__ __ _ ___| |_  | |_) | ___  ___        *       \n"
            " *     |   \\       /   |     |  __/ _` / __| __| |  _ < / _ \\/ _ \\       *    \n"
            " *           \\   /           | | | (_| \\__ \\ |_  | |_) |  __/  __/       *    \n"
            " *             V             |_|  \\__,_|___/\\__| |____/ \\___|\\___|       *   \n"
            " *                                                                       *       \n"
            " * * * * * * * * * * * * FastBee物联网平台[✔启动成功] * * * * * * * * * * * *        \n"
        )
        # 连接后订阅, enable为false表示使用emq
        if not self.enabled:
            try:
                from fastbee.web import container

                topicsPost = container.bean(  # noqa: N806
                    "com.fastbee.common.utils.gateway.mq.TopicsUtils"
                ).getAllPost()
                self.client.subscribe(topicsPost.topics, topicsPost.qos)
                log.info("mqtt监控主题,%s", str(list(topicsPost.topics)))
            except Exception as e:  # noqa: BLE001 -- the MqttException of the subscribe
                log.error("=>订阅主题失败 error=%s", str(e))

    # ------------------------------------------------- paho-mqtt's V2 callback surface

    def on_connect(self, client, userdata, flags, reason_code, properties=None):
        """connectComplete(reconnect, serverURI): paho delivers every CONNACK here, Java's
        callback only the accepted ones; the manual connect of initialize (or of
        connectionLost's loop) is what arrives, so reconnect is false."""
        value = getattr(reason_code, "value", reason_code)
        if not value:
            self.connectComplete(False, "")

    def on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        """connectionLost(cause): only the unexpected loss starts Java's 1 s retry loop; a clean
        disconnect never reaches it (paho-java does not call it either)."""
        value = getattr(reason_code, "value", reason_code)
        if not value:
            return
        reconnector = threading.Thread(target=self.connectionLost, args=(reason_code,), daemon=True)
        reconnector.start()

    def on_message(self, client, userdata, message):
        self.messageArrived(message.topic, message)
