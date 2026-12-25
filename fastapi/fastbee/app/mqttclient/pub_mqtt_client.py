"""com.fastbee.mqttclient.PubMqttClient (springboot/fastbee-plugs/fastbee-mqtt-client/src/main/java/com/fastbee/mqttclient/PubMqttClient.java):
发布服务mqtt客户端.  The platform's own MQTT client, a real paho-mqtt connection over TCP back
to the replica's own broker, so the session map holds a server-<millis> session exactly as the
Java backend's does (paho-java there, paho-mqtt here).  Publishes come from the HTTP worker
threads; the broker answers on its own pipeline worker threads and paho runs the network loop
on its own thread — none of them is the event loop."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.client import CallbackAPIVersion

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.utils.date_utils import getTimestamp
from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import JavaError

log = logging.getLogger("fastbee.PubMqttClient")

# org.eclipse.paho.client.mqttv3.internal.nls.messages: MqttException.getMessage() is the
# catalog text of the reason code, and that text is what the callers log or store
_MQTT_MESSAGES = {
    32000: "Timed out waiting for a response from the server",
    32001: "Internal error, caused by no new message IDs being available",
    32002: "Timed out while waiting to write messages to the server",
    32100: "Client is connected",
    32101: "Client is disconnected",
    32102: "Client is currently disconnecting",
    32103: "Unable to connect to server",
    32104: "Client is not connected",
    32109: "Connection lost",
    32110: "Connect already in progress",
    32111: "Client is closed",
    32200: "Persistence already in use",
    32201: "Token already in use",
    32202: "Too many publishes in progress",
}


class MqttException(JavaError):
    """org.eclipse.paho.client.mqttv3.MqttException."""

    def __init__(self, reason_code: int) -> None:
        super().__init__(
            _MQTT_MESSAGES.get(reason_code, str(reason_code)),
            "org.eclipse.paho.client.mqttv3.MqttException",
        )
        self.reasonCode = reason_code  # noqa: N815


class MqttConnectOptions:
    """org.eclipse.paho.client.mqttv3.MqttConnectOptions, the fields setOptions() writes."""

    def __init__(self) -> None:
        self.connectionTimeout = 30  # noqa: N815
        self.keepAliveInterval = 60  # noqa: N815
        self.userName = None  # noqa: N815
        self.password = None  # noqa: N815
        self.automaticReconnect = False  # noqa: N815
        self.cleanSession = True  # noqa: N815


class _Token:
    """IMqttToken: complete once the CONNACK arrived (or the attempt finished failing)."""

    def __init__(self, complete: bool) -> None:
        self.complete = complete

    def isComplete(self) -> bool:  # noqa: N802
        return self.complete


class PubMqttClient:
    def __init__(self) -> None:
        self.mqttConfig = container.bean("com.fastbee.mqttclient.MqttClientConfig")  # noqa: N815
        self.mqttCallBack = container.bean("com.fastbee.mqttclient.PubMqttCallBack")  # noqa: N815
        # /** 连接配置 */
        self.options: MqttConnectOptions | None = None
        # /** MQTT异步客户端 */
        self.client: Any = None
        # /** 是否连接标记 */
        self.isConnected = False  # noqa: N815
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # noqa: N815
        self.listener = None
        self._initialize_lock = threading.Lock()
        # the listener port the broker actually binds (the configured value stays hostUrl)
        self._listen_port = int(os.environ.get("FASTBEE_BROKER_LISTEN_PORT", 0)) or int(
            settings.get("server.broker.port")
        )

    # /** 启动MQTT客户端 */
    def initialize(self) -> None:
        with self._initialize_lock:
            try:
                self.setOptions()
                self.createClient()
                while not self.client.is_connected():
                    token = self.connect(self.options)
                    if token is not None and token.isComplete():
                        log.debug("=>内部MQTT客户端启动成功")
                        self.isConnected = True
                        break
                    log.debug("=>内部mqtt客户端连接中...")
                    time.sleep(20)
            except MqttException as ex:
                log.error("=>MQTT客户端初始化异常", exc_info=ex)
            except Exception as e:  # noqa: BLE001 -- the refused sockets and closed clients
                log.error("=>连接MQTT服务器异常", exc_info=e)
                self.isConnected = False

    def setListener(self, listener) -> None:  # noqa: N802
        """@Setter on the listener field, StartBoot's first call."""
        self.listener = listener

    def createClient(self) -> None:
        try:
            if self.client is None:
                # /*host为主机名，clientId是连接MQTT的客户端ID*/
                self.client = mqtt.Client(
                    CallbackAPIVersion.VERSION2,
                    client_id=self.getClientId(),
                    protocol=mqtt.MQTTv311,
                    # paho's own reconnect stays off: connectionLost's 1 s loop is the one
                    # reconnect mechanism, as the Java client's own retry loop is
                    reconnect_on_failure=False,
                )
                # 设置回调函数
                self.client.on_connect = self.mqttCallBack.on_connect
                self.client.on_disconnect = self.mqttCallBack.on_disconnect
                self.client.on_message = self.mqttCallBack.on_message
                self.mqttCallBack.setClient(self)
                self.mqttCallBack.setOptions(self.options)
                self.mqttCallBack.setEnabled(self.mqttConfig.enabled)
                self.mqttCallBack.setListener(self.listener)
        except Exception as e:  # noqa: BLE001
            log.error("=>mqtt客户端创建错误", exc_info=e)

    # /** 设置连接属性 */
    def setOptions(self) -> None:  # noqa: N802
        if self.options is not None:
            self.options = None
        options = MqttConnectOptions()
        options.connectionTimeout = self.mqttConfig.timeout
        options.keepAliveInterval = self.mqttConfig.keepalive
        options.userName = self.mqttConfig.username  # noqa: N806
        options.password = self.mqttConfig.password  # noqa: N806
        # 设置自动重新连接
        options.automaticReconnect = True  # noqa: N806
        # /*设置为false，断开连接，不清除session，重连后还是原来的session 保留订阅的主题，能接收离线期间的消息*/
        options.cleanSession = True  # noqa: N806
        self.options = options

    def connect(self, options: MqttConnectOptions) -> _Token:
        """client.connect(options) of the callback's client handle: the CONNECT out, then the
        CONNACK the loop thread receives — complete then, as the Java token is.  paho-mqtt
        carries the options in attributes (setUserName/setPassword/setCleanSession land here),
        the socket is non-blocking so the loop thread must run for the CONNECT to leave and
        the CONNACK to arrive, and a refused socket is the MqttException(32103) the Java
        connect raises."""
        self.client.username_pw_set(options.userName, options.password)
        self.client.clean_session = options.cleanSession
        try:
            rc = self.client.connect("127.0.0.1", self._listen_port, keepalive=options.keepAliveInterval)
        except OSError:
            raise MqttException(32103) from None
        if rc != mqtt.MQTT_ERR_SUCCESS:
            return _Token(complete=False)
        # the network thread of THIS client (a second call answers MQTT_ERR_INVAL and stays)
        self.client.loop_start()
        deadline = time.monotonic() + max(options.connectionTimeout, 1)
        while time.monotonic() < deadline:
            if self.client.is_connected():
                return _Token(complete=True)
            time.sleep(0.02)
        return _Token(complete=False)

    def getServerURI(self) -> str:  # noqa: N802
        return self.mqttConfig.hostUrl

    def subscribe(self, topics: list, qos: list) -> None:
        """client.subscribe(topics, qos) of the EMQX-mode connectComplete."""
        self.client.subscribe(topics, qos)

    # /** 断开与mqtt的连接 */
    def disconnect(self) -> None:
        # 判断客户端是否null 是否连接
        if self.client is not None and self.client.is_connected():
            try:
                self.client.disconnect()
            except MqttException as e:
                log.error("=>断开mqtt连接发生错误 message=%s", str(e))
                raise e
        self.client = None

    # /** 重新连接MQTT */
    def refresh(self) -> None:
        self.disconnect()
        self.initialize()

    # /** 拼接客户端id */
    def getClientId(self) -> str:  # noqa: N802
        return FastBeeConstant.SERVER.WM_PREFIX + str(getTimestamp())

    # ------------------------------------------------- the two publish overloads

    def publish_bytes(self, message: bytes, topic: str, retained: bool, qos: int) -> None:
        """publish(byte[] message, String topic, boolean retained, int qos): the frames out and
        the token awaited; the MqttException text is the caller's ServiceException."""
        # 设置mqtt消息
        info = self.client.publish(topic, message, qos, retain=retained)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise MqttException(32104)
        info.wait_for_publish(timeout=30)

    def publish(self, qos: int, retained: bool, topic: str, push_message: str) -> None:  # noqa: A002
        """publish(int qos, boolean retained, String topic, String pushMessage): the send
        counters first, the frames out, an MqttException logged and swallowed."""
        self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SEND_TOTAL, -1)
        self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SEND_TODAY, 60 * 60 * 24)
        try:
            info = self.client.publish(topic, push_message.encode("utf-8"), qos, retain=retained)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise MqttException(32104)
            info.wait_for_publish(timeout=30)
            log.info("发布主题[%s],发布消息[%s]", topic, push_message)
        except MqttException as e:
            # MqttPersistenceException printStackTrace / MqttException log.error, both swallowed
            log.error("=>发布主题时发生错误 topic=%s,message=%s", topic, str(e))
