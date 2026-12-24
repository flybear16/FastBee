"""com.fastbee.mqtt.handler.MqttConnect (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttConnect.java):
the CONNECT handler: the session, the auth check, the takeover of the same client id, the
stored will, and the CONNACK."""

from __future__ import annotations

import logging

from fastbee.app.base.session.session import Session
from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.common.enums.server_type import ServerType
from fastbee.app.common.utils.date_utils import getNowDate
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message import ByteBuf
from fastbee.app.mqtt.codec.mqtt_message_factory import newMessage
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttConnAckVariableHeader, MqttPublishVariableHeader
from fastbee.app.mqtt.codec.mqtt_version import MqttVersion
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.web import container

log = logging.getLogger("fastbee.MqttConnect")


class MqttConnect(MqttHandler):
    # @Process(type = MqttMessageType.CONNECT)
    PROCESS_TYPE = MqttMessageType.CONNECT

    def __init__(self) -> None:
        self.authService = container.bean("com.fastbee.mqtt.auth.AuthService")  # noqa: N815
        self.mqttAccessControl = container.bean("com.fastbee.mqtt.acl.MqttAccessControl")  # noqa: N815
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        from fastbee.app.mqtt.codec.mqtt_connect_return_code import MqttConnectReturnCode

        connectMessage = message
        # /*获取客户端Id*/
        clientId = connectMessage.payload().clientIdentifier
        if "&" in clientId:
            clientId = clientId.split("&")[1]
        log.debug("=>客户端:%s 建立 MQTT 连接", clientId)
        # /*获取session*/
        session = Session()
        # /*mqtt版本*/
        version = MqttVersion.fromProtocolNameAndLevel(
            connectMessage.variableHeader().name, connectMessage.variableHeader().version
        )
        cleanSession = connectMessage.variableHeader().cleanSession
        session.handlerContext = ctx
        session.version = version
        session.clientId = clientId
        session.cleanSession = cleanSession
        session.username = connectMessage.payload().userName
        session.connected_at = getNowDate()
        socketAddress = ctx.channel().remoteAddress()  # noqa: N806
        session.ip = socketAddress.getAddress().getHostAddress()
        session.serverType = ServerType.MQTT
        # /*设置客户端ping时间*/
        header = connectMessage.variableHeader()
        if header.keepAliveTimeSeconds > 0 and session.keepAliveMax >= header.keepAliveTimeSeconds:
            session.keepAlive = header.keepAliveTimeSeconds
        # /*mqtt客户端登录校验*/
        if not self.check(session, connectMessage):
            log.error("=>客户端:%s,连接异常", clientId)
            session.handlerContext.close()
            return

        # /*保存ClientId 和 session 到Attribute*/
        AttributeUtils.setClientId(ctx.channel(), clientId)
        AttributeUtils.setSession(ctx.channel(), session)
        from fastbee.app.mqtt.manager.session_manger import SessionManger

        SessionManger.removeClient(clientId)
        session.connected = True

        SessionManger.buildSession(clientId, session)
        self.handleWill(connectMessage)  # noqa: N802
        from fastbee.app.mqtt.manager.response_manager import ResponseManager

        ResponseManager.responseMessage(
            session,
            newMessage(
                MqttFixedHeader(MqttMessageType.CONNACK, False, MqttQoS.AT_MOST_ONCE, False, 0x02),
                MqttConnAckVariableHeader(MqttConnectReturnCode.CONNECTION_ACCEPTED, False),
                None,
            ),
            True,
        )

    # /** 遗嘱消息处理 */
    def handleWill(self, message) -> None:  # noqa: N802
        from fastbee.app.mqtt.codec.mqtt_qos import valueOf as qos_of

        # /*如果没有设置处理遗嘱消息，返回*/
        if not message.variableHeader().willFlag:
            return
        # /*生成客户端model*/
        publishMessage = newMessage(
            MqttFixedHeader(
                MqttMessageType.PUBLISH,
                False,
                qos_of(message.variableHeader().willQos),
                message.variableHeader().willRetain,
                0,
            ),
            MqttPublishVariableHeader(message.payload().willTopic, 0),
            ByteBuf(message.payload().willMessageInBytes),
        )

        from fastbee.app.mqtt.manager.will_message_manager import WillMessageManager
        from fastbee.app.mqtt.model.will_message import WillMessage

        msg = WillMessage(
            clientId=message.payload().clientIdentifier,
            cleanSession=message.variableHeader().cleanSession,
            topic=message.payload().willTopic,
            message=publishMessage,
        )
        WillMessageManager.push(msg)

    # /** 客户端连接校验 */
    def check(self, session: Session, message) -> bool:  # noqa: N802, A002
        clientId = message.payload().clientIdentifier
        # /*根据用户名，密码校验*/
        username = message.payload().userName
        passwordBytes = message.payload().passwordInBytes  # noqa: N806
        password = None if passwordBytes is None else bytes(passwordBytes).decode("utf-8")
        # /*验证失败，应答客户端*/
        from fastbee.app.mqtt.codec.mqtt_connect_return_code import MqttConnectReturnCode
        from fastbee.app.mqtt.manager.response_manager import ResponseManager
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        principal = self.authService.authenticateWithPeer(clientId, username, password, session.ip)
        if principal is None:
            connAckMessage = MqttMessageUtils.buildConntAckMessage(  # noqa: N806
                MqttConnectReturnCode.CONNECTION_REFUSED_BAD_USER_NAME_OR_PASSWORD, False
            )
            ResponseManager.responseMessage(session, connAckMessage, True)
            return False
        if (
            principal.clientType == "SERVER"
            and message.variableHeader().willFlag
            and not self.mqttAccessControl.canPublish(principal, message.payload().willTopic)
        ):
            connAckMessage = MqttMessageUtils.buildConntAckMessage(  # noqa: N806
                MqttConnectReturnCode.CONNECTION_REFUSED_NOT_AUTHORIZED, False
            )
            ResponseManager.responseMessage(session, connAckMessage, True)
            return False
        session.principal = principal
        return True
