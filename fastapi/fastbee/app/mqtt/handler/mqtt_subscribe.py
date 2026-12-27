"""com.fastbee.mqtt.handler.MqttSubscribe (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttSubscribe.java):
the SUBSCRIBE handler: the filter validation, the per-topic ACL (grant 128 on deny), the
routing maps, the SUBACK and the retained delivery."""

from __future__ import annotations

import logging
import time

from fastbee.app.base.session.session import Session
from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.utils.gateway.mq.topics_utils import TopicsUtils
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_payloads import MqttSubAckPayload
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.codec.mqtt_qos import valueOf as _qos_valueOf
from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttMessageIdVariableHeader
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.app.mqtt.model import client_message_factory
from fastbee.web import container

log = logging.getLogger("fastbee.MqttSubscribe")


class MqttSubscribe(MqttHandler):
    # @Process(type = MqttMessageType.SUBSCRIBE)
    PROCESS_TYPE = MqttMessageType.SUBSCRIBE

    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.mqttAccessControl = container.bean("com.fastbee.mqtt.acl.MqttAccessControl")  # noqa: N815

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        self.subscribe(ctx, message)

    def subscribe(self, ctx, message) -> None:  # noqa: N802, A002
        # /*获取session*/
        session: Session | None = AttributeUtils.getSession(ctx.channel())
        if session is None:
            ctx.close()
            return
        # /*获取客户端订阅的topic列表*/
        topList = message.payload().topicSubscriptions  # noqa: N806
        # /*获取topicName列表*/
        topicNameList = [subscription.topicName() for subscription in topList]
        log.debug("=>客户端:%s,订阅主题:%s", session.clientId, _json_text(topicNameList))
        if not TopicsUtils.validTopicFilter(topicNameList):
            log.error("=>订阅主题不合法:%s", _json_text(topicNameList))
            ctx.close()
            return
        grants = []
        permitted = []
        for subscription in topList:
            allowed = self.mqttAccessControl.canSubscribe(session.principal, subscription.topicName())
            grants.append(subscription.qualityOfService().value if allowed else 128)
            if allowed:
                permitted.append(subscription)
        # /*存储到本地topic缓存*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        for subscription in permitted:
            topicName = subscription.topicName()
            ClientManager.push(topicName, session)
            # /*累计订阅数*/
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SUBSCRIBE_TOTAL, -1)
        # /*更新客户端ping*/
        ClientManager.updatePing(session.clientId)
        # /*应答客户端订阅成功*/
        from fastbee.app.mqtt.codec.mqtt_message import MqttSubAckMessage
        from fastbee.app.mqtt.manager.response_manager import ResponseManager

        subAckMessage = MqttSubAckMessage(  # noqa: N806
            MqttFixedHeader(MqttMessageType.SUBACK, False, MqttQoS.AT_MOST_ONCE, False, 0),
            getattr(MqttMessageIdVariableHeader, "from")(message.variableHeader().messageId),
            MqttSubAckPayload(grants),
        )
        ResponseManager.responseMessage(session, subAckMessage, True)
        # /*客户端订阅了遗留消息主题后，推送遗留消息给客户端*/
        for topic in permitted:
            self.retain(topic.topicName(), session, topic.qualityOfService())

    # /** 推送遗留消息 */
    def retain(self, topicName: str, session: Session, mqttQoS) -> None:  # noqa: N802, A002
        from fastbee.app.mqtt.manager.retain_msg_manager import RetainMsgManager

        message = RetainMsgManager.getRetain(topicName)
        if message is None:
            return
        qos = mqttQoS if message.qos > mqttQoS.value else _qos_valueOf(message.qos)
        value = qos.value
        if value == 0:
            self.buildMessage(qos, topicName, 0, message.message, session)  # noqa: N802
        elif value in (1, 2):
            # /*使用实时时间戳充当 packId*/ — Java's (int) currentTimeMillis() truncates in
            # ByteBuf.writeShort, so the on-wire id is the low 16 bits; mirror that here.
            self.buildMessage(qos, topicName, int(_now_millis()) & 0xFFFF, message.message, session)  # noqa: N802

    # /*组装推送数据*/
    def buildMessage(self, qos, topicName: str, packetId: int, message: bytes, session: Session) -> None:  # noqa: N802
        # /*生成客户端model*/
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        clientMessage = client_message_factory.of(qos, topicName, False, message)
        # /*组建推送消息*/
        publishMessage = MqttMessageUtils.buildPublishMessage(clientMessage, packetId)
        # /*推送消息*/
        from fastbee.app.mqtt.manager.response_manager import ResponseManager

        ResponseManager.publishClients(publishMessage, session)


def _json_text(value) -> str:
    """com.alibaba.fastjson2.JSON.toJSONString of the log argument."""
    import json

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _now_millis() -> int:
    return time.time_ns() // 1_000_000
