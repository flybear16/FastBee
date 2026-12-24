"""com.fastbee.base.session.Session (springboot/fastbee-server/base-server/src/main/java/com/fastbee/base/session/Session.java):
会话, the record one connected client keeps in the session store.  The reactive request
machinery (notify/request/response, Packet) belongs to the non-MQTT transports; the MQTT
broker reads the scalars, the channel-bound fields (channel, handlerContext, remover,
remoteAddress) and the auth principal.  The field list is the JSON the client list answers."""

from __future__ import annotations

import threading

from fastbee.web.jackson import Field, JavaBean


class Session(JavaBean):
    __java_name__ = "com.fastbee.base.session.Session"

    __fields__ = (
        Field('udp', 'boolean', False, 'udp'),
        # Function<Session, Boolean> remover: never set on the MQTT path
        Field('remover', 'Function', None, 'remover'),
        Field('channel', 'Channel', None, 'channel'),
        Field('clientId', 'String', None, 'clientId'),
        Field('productId', 'String', None, 'productId'),
        Field('sessionManager', 'SessionManager', None, 'sessionManager'),
        Field('remoteAddress', 'InetSocketAddress', None, 'remoteAddress'),
        Field('remoteAddressStr', 'String', None, 'remoteAddressStr'),
        Field('creationTime', 'long', 0, 'creationTime'),
        Field('lastAccessTime', 'long', 0, 'lastAccessTime'),
        Field('attributes', 'Map', None, 'attributes'),
        Field('sessionId', 'String', None, 'sessionId'),
        # AtomicInteger: Jackson writes the int
        Field('serialNo', 'int', 0, 'serialNo'),
        Field('keepAlive', 'int', 60, 'keepAlive'),
        # mqtt版本号
        Field('version', 'MqttVersion', None, 'version'),
        # 是否清楚会话
        Field('cleanSession', 'Boolean', False, 'cleanSession'),
        # mqtt账号
        Field('username', 'String', None, 'username'),
        # 是否链接
        Field('connected', 'Boolean', False, 'connected'),
        # mqtt消息类型
        Field('mqttMessageType', 'MqttMessageType', None, 'mqttMessageType'),
        Field('keepAliveMax', 'int', 120, 'keepAliveMax'),
        # 主题
        Field('topicName', 'String', None, 'topicName'),
        # Channel处理类上下文
        Field('handlerContext', 'ChannelHandlerContext', None, 'handlerContext'),
        Field('topics', 'List', None, 'topics'),
        Field('topicCount', 'Integer', None, 'topicCount'),
        Field('connected_at', 'Date', None, 'connected_at', 'yyyy-MM-dd HH:mm:ss'),
        Field('ip', 'String', None, 'ip'),
        # 服务协议类型 MQTT，TCP UDP COAP
        Field('serverType', 'ServerType', None, 'serverType'),
        # 认证主体，记录这条连接代表哪个平台用户，供 PUBLISH 阶段做设备归属校验
        Field('principal', 'MqttClientPrincipal', None, 'principal'),
        # private final Map<String, MonoSink> topicSubscribers = new HashMap<>()
        Field('topicSubscribers', 'Map', dict, 'topicSubscribers'),
        # isRegistered(): clientId != null
        Field('registered', 'boolean', False, 'registered', derived=True),
    )

    def __init__(self, **values) -> None:
        super().__init__(**values)
        self._serial_no_lock = threading.Lock()

    # /** 判断设备是否已经注册上线 */
    def isRegistered(self) -> bool:  # noqa: N802
        return self.clientId is not None

    # the getter Jackson writes as "registered"
    @property
    def registered(self) -> bool:
        return self.isRegistered()

    # /** 获取流水号 */
    def nextSerialNO(self) -> int:  # noqa: N802
        """nextSerialNO(): 0xffff wraps to 0, then one past the read value."""
        with self._serial_no_lock:
            current = self.serialNo
            nxt = 0 if current > 0xFFFF else current
            self.serialNo = nxt + 1
            return nxt
