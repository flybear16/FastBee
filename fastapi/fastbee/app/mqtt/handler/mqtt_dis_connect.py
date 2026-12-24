"""com.fastbee.mqtt.handler.MqttDisConnect (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttDisConnect.java):
the DISCONNECT handler: the device offline side effects of removeClient, the routing maps
cleaned, and the session's channel closed by removeClient."""

from __future__ import annotations

import logging

from fastbee.app.base.session.session import Session
from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler

log = logging.getLogger("fastbee.MqttDisConnect")


class MqttDisConnect(MqttHandler):
    # @Process(type = MqttMessageType.DISCONNECT)
    PROCESS_TYPE = MqttMessageType.DISCONNECT

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        # /*获取clientId*/
        clientId = AttributeUtils.getClientId(ctx.channel())
        # /*获取session*/
        session: Session = AttributeUtils.getSession(ctx.channel())
        log.debug("=>客户端正常断开,clientId:[%s]", clientId)
        try:
            if not session.connected:
                session.handlerContext.close()
                return
            # /*处理断开客户端连接*/
            from fastbee.app.mqtt.manager.session_manger import SessionManger

            SessionManger.pingTimeout(session.clientId)
            # /*移除相关topic*/
            from fastbee.app.mqtt.manager.client_manager import ClientManager

            ClientManager.remove(session.clientId)
        except Exception:  # noqa: BLE001
            log.error("=>客户端断开连接异常:%s", session)
