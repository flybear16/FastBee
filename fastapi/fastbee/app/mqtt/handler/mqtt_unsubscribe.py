"""com.fastbee.mqtt.handler.MqttUnsubscribe (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttUnsubscribe.java):
the UNSUBSCRIBE handler: the topic bindings out of the routing map, the UNSUBACK.  The
clientTopicMap is untouched, as in Java."""

from __future__ import annotations

import logging

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler

log = logging.getLogger("fastbee.MqttUnsubscribe")


class MqttUnsubscribe(MqttHandler):
    # @Process(type = MqttMessageType.UNSUBSCRIBE)
    from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType as _T

    PROCESS_TYPE = _T.UNSUBSCRIBE

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        unsubscribeMessage = message
        topics = unsubscribeMessage.payload().topics
        log.debug("=>收到取消订阅请求,topics%s", topics)
        session = AttributeUtils.getSession(ctx.channel())
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        for topic in topics:
            ClientManager.unsubscribe(topic, session)
        from fastbee.app.mqtt.manager.response_manager import ResponseManager
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        unsubAckMessage = MqttMessageUtils.buildUnsubAckMessage(unsubscribeMessage)  # noqa: N806
        ResponseManager.responseMessage(session, unsubAckMessage, True)
        # /*更新客户端平台时间*/
        ClientManager.updatePing(session.clientId)
