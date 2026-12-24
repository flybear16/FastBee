"""com.fastbee.mqtt.manager.ResponseManager (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/ResponseManager.java):
the writes to a connection: the responses, the single-client sends and the fan-out publish a
subscriber receives (the publish re-wrapped with the publisher's packetId)."""

from __future__ import annotations

import logging

log = logging.getLogger("fastbee.ResponseManager")


class ResponseManager:

    # /** 发送信息：用于服务端收到消息客户端数据后，向客户端发送响应信息 */
    @staticmethod
    def responseMessage(session, msg, flush: bool) -> None:  # noqa: N802
        future = session.handlerContext.writeAndFlush(msg) if flush else session.handlerContext.write(msg)
        future.addListener(_write_listener(session, msg))

    # /** 发送信息:用于服务端向客户端通过clientID下发消息(单客户端) */
    @staticmethod
    def sendMessage(msg, clientId: str, flush: bool) -> None:  # noqa: N802
        from fastbee.app.mqtt.manager.session_manger import SessionManger

        session = SessionManger.getSession(clientId)
        if session is None or session.handlerContext is None:
            return
        ResponseManager.responseMessage(session, msg, flush)

    # /** 推送消息给订阅客户端(所有订阅客户端) */
    @staticmethod
    def publishClients(msg, session) -> None:  # noqa: N802
        from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
        from fastbee.app.mqtt.codec.mqtt_message import MqttPublishMessage
        from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
        from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttPublishVariableHeader
        from fastbee.web import container

        try:
            principal = session.principal
            if principal is None or (
                (principal.web or str(principal.clientType) == "SERVER")
                and not container.bean("com.fastbee.mqtt.acl.MqttAccessControl").canSubscribe(
                    principal, msg.variableHeader().topicName
                )
            ):
                session.handlerContext.close()
                return
            channel = session.handlerContext.channel()
            qos = msg.fixedHeader().qosLevel
            sendBuf = msg.payload().retainedDuplicate()  # msg.content().retainedDuplicate()
            sendBuf.resetReaderIndex()
            # /*配置推送消息类型*/
            Header = MqttFixedHeader(MqttMessageType.PUBLISH, False, qos, msg.fixedHeader().isRetain, 0)  # noqa: N806
            # /*设置topic packetId*/
            publishVariableHeader = MqttPublishVariableHeader(
                msg.variableHeader().topicName, msg.variableHeader().packetId
            )
            # /*推送消息*/
            publishMessage = MqttPublishMessage(Header, publishVariableHeader, sendBuf)
            channel.writeAndFlush(publishMessage)

        except Exception as e:  # noqa: BLE001
            log.error("=>发送消息异常 %s", msg, exc_info=e)


def _write_listener(session, msg):
    def listener(future) -> None:
        if not future.isSuccess():
            log.error("=>响应设备[%s],发送消息:%s,失败原因:%s", session.clientId, msg, future.cause)

    return listener
