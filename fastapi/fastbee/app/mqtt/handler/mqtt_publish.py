"""com.fastbee.mqtt.handler.MqttPublish (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttPublish.java):
客户端消息推送处理类 — the ACL, the retained store, the acks, the fan-out, the receive counters,
and the uplink seam (sendToMQ/sendTestToMQ, whose rule-script and report processing is unit R2)."""

from __future__ import annotations

import logging

from fastbee.app.base.session.session import Session
from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.core.mq.device_report_bo import DeviceReportBo
from fastbee.app.common.enums.server_type import ServerType
from fastbee.app.common.utils.date_utils import getNowDate
from fastbee.app.mqtt.codec.mqtt_fixed_header import MqttFixedHeader
from fastbee.app.mqtt.codec.mqtt_message import MqttPublishMessage
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler
from fastbee.app.mqtt.model import client_message_factory
from fastbee.web import container

log = logging.getLogger("fastbee.MqttPublish")


class MqttPublish(MqttHandler):
    # @Process(type = MqttMessageType.PUBLISH)
    PROCESS_TYPE = MqttMessageType.PUBLISH

    def __init__(self) -> None:
        self.messageStore = container.bean("com.fastbee.mqtt.service.IMessageStore")  # noqa: N815
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.ruleProcess = None  # RuleProcess, the R2 seam
        self.mqttAccessControl = container.bean("com.fastbee.mqtt.acl.MqttAccessControl")  # noqa: N815

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        publishMessage: MqttPublishMessage = message
        # /*获取客户端id*/
        clientId = AttributeUtils.getClientId(ctx.channel())
        topicName = publishMessage.variableHeader().topicName
        session: Session | None = AttributeUtils.getSession(ctx.channel())
        if not self.mqttAccessControl.canPublish(
            session.principal if session is not None else None,
            topicName,
            publishMessage.payload().toString("utf-8"),
        ):
            # MQTT 3.1.1 has no negative PUBACK: terminate denied connections rather than
            # silently hanging QoS1.
            ctx.close()
            return
        log.debug(
            "=>***客户端[%s],主题[%s],推送消息[%s]", clientId, topicName, _hex_dump(publishMessage.payload())
        )
        # 以get结尾是模拟客户端数据,只转发消息
        if topicName.endswith(FastBeeConstant.MQTT.PROPERTY_GET_SIMULATE):
            self.callBack(session, publishMessage, clientId)  # noqa: N802
            self.sendTestToMQ(publishMessage)
        else:
            # /*发布权限校验：web端只能操作自己名下的设备*/
            # /*推送保留信息*/
            self.pubRetain(publishMessage)
            # /*响应客户端消息到达Broker*/
            self.callBack(session, publishMessage, clientId)
            # /*推送到订阅的客户端*/
            self.sendMessageToClients(publishMessage)
            # /*推送到MQ处理*/
            self.sendToMQ(publishMessage)
            # /*累计接收消息数*/
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_RECEIVE_TOTAL, -1)
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_RECEIVE_TODAY, 60 * 60 * 24)

    # /** 消息推送 */
    def sendToMQ(self, message: MqttPublishMessage) -> None:  # noqa: N802
        # /*获取topic*/
        topicName = message.variableHeader().topicName
        source = message.payload().getBytes()
        # /*只处理上报数据*/
        if not topicName.endswith(FastBeeConstant.MQTT.UP_TOPIC_SUFFIX):
            return
        reportBo = DeviceReportBo(
            serialNumber=self.topicsUtils.parseSerialNumber(topicName),
            topicName=topicName,
            packetId=message.variableHeader().packetId,
            platformDate=getNowDate(),
            data=bytes(message.payload().getBytes()),
            serverType=ServerType.MQTT,
        )
        from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant as _C

        if (
            topicName.endswith(_C.TOPIC.MSG_REPLY)
            or topicName.endswith(_C.TOPIC.SUB_UPGRADE_REPLY)
            or topicName.endswith(_C.TOPIC.UPGRADE_REPLY)
        ):
            # /*设备应答服务器回调数据*/
            reportBo.reportType = 2
        else:
            # /*设备上报数据*/
            reportBo.reportType = 1
        # 规则引擎脚本处理,完成后返回结果 — RuleProcess is the runtime unit's next step (R2):
        # until it is ported the script pass answers nothing and the topic and payload stand.
        context = _process_rule_script(self.ruleProcess, reportBo.serialNumber, 1, topicName, _to_string(source))
        from fastbee.app.common.utils.string_utils import isNotEmpty

        if context is not None and isNotEmpty(context.get("payload")) and isNotEmpty(context.get("topic")):
            reportBo.topicName = context.get("topic")
            reportBo.data = context.get("payload").encode("utf-8")
        if "property" in reportBo.topicName:
            _parse_report_msg(reportBo)

    # /** 发送模拟数据进行处理 */
    def sendTestToMQ(self, message: MqttPublishMessage) -> None:  # noqa: N802
        # /*获取topic*/
        topicName = message.variableHeader().topicName
        reportBo = DeviceReportBo(
            serialNumber=self.topicsUtils.parseSerialNumber(topicName),
            topicName=topicName,
            packetId=message.variableHeader().packetId,
            platformDate=getNowDate(),
            data=bytes(message.payload().getBytes()),
        )
        # MessageProducer.sendOtherMsg(reportBo): the uplink queue is the R2 seam, nothing consumes
        # it until then
        _send_other_msg(reportBo)

    # /** 推送消息到订阅客户端 */
    def sendMessageToClients(self, message: MqttPublishMessage) -> None:  # noqa: N802
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.pubTopic(message)

    # /** 应答客户端，消息到达Broker */
    def callBack(self, session: Session, message: MqttPublishMessage, clientId: str) -> None:  # noqa: N802
        # /*获取消息等级*/
        mqttQoS = message.fixedHeader().qosLevel  # noqa: N806
        packetId = message.variableHeader().packetId
        header = None
        value = mqttQoS.value
        if value in (0, 1):
            # /*0,1消息等级，直接回复*/
            header = MqttFixedHeader(MqttMessageType.PUBACK, False, mqttQoS, False, 0)
        elif value == 2:
            # 处理Qos2的消息确认
            if not self.messageStore.outRelContains(packetId):
                self.messageStore.saveRelInMsg(packetId)
            header = MqttFixedHeader(MqttMessageType.PUBREC, False, MqttQoS.AT_MOST_ONCE, False, 0)
        # /*处理消息等级*/
        self.handleMqttQos(packetId, mqttQoS, True, clientId)  # noqa: N802
        # /*响应客户端*/
        from fastbee.app.mqtt.codec.mqtt_variable_headers import MqttMessageIdVariableHeader

        variableHeader = None
        if packetId > 0:
            variableHeader = getattr(MqttMessageIdVariableHeader, "from")(packetId)
        from fastbee.app.mqtt.codec.mqtt_message import MqttPubAckMessage
        from fastbee.app.mqtt.manager.response_manager import ResponseManager

        ackMessage = MqttPubAckMessage(header, variableHeader)
        if mqttQoS.value >= 1:
            ResponseManager.responseMessage(session, ackMessage, True)
        # /*更新客户端ping时间*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.updatePing(session.clientId)

    # /** Qos不同消息处理 */
    def handleMqttQos(self, packetId: int, qoS, clearSession: bool, clientId: str) -> None:  # noqa: N802, A003

        if qoS == MqttQoS.AT_LEAST_ONCE or qoS == MqttQoS.EXACTLY_ONCE:
            clientMessage = client_message_factory.of(clientId, qoS, None, False)
            self.messageStore.savePubMsg(packetId, clientMessage)

    # /** 推送保留信息 */
    def pubRetain(self, message: MqttPublishMessage) -> None:  # noqa: N802
        self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_RETAIN_TOTAL, -1)
        # /*根据message.fixedHeader().isRetain() 判断是否有保留信息*/
        from fastbee.app.mqtt.manager.retain_msg_manager import RetainMsgManager

        RetainMsgManager.pushMessage(message)


def _hex_dump(buf) -> str:
    """io.netty.buffer.ByteBufUtil.hexDump."""
    return bytes(buf.getBytes()).hex()


def _to_string(source: bytes) -> str:
    """new String(source): the platform default charset over the bytes."""
    return source.decode("utf-8", "replace")


def _process_rule_script(ruleProcess, serialNumber: str, event: int, topicName: str, payload: str):
    """ruleProcess.processRuleScript(sn, event, topic, payload): the rule scripts run on the
    LiteFlow port of unit R2; the seam answers null, so the topic and payload stand."""
    if ruleProcess is None:
        log.debug("ruleProcess seam (R2): script pass skipped, sn=%s", serialNumber)
        return None
    return ruleProcess.processRuleScript(serialNumber, event, topicName, payload)


def _parse_report_msg(reportBo) -> None:  # noqa: N802, A002
    """deviceReportMessageService.parseReportMsg(bo), the R1-observable part: the device the
    topic names must exist (a missing one is 设备不存在), and the payload must read as the JSON
    protocol's array — anything fastjson2 cannot read is 数据解析异常[...].  Both throw before
    the handler's receive counters run, which is what the broker's client sees.  What follows
    the parse — handlerReportMessage's reportData with the model values, the Redis cache and
    the log rows — is the uplink processing of unit R2 and logs here until then."""
    from fastbee.web import container
    from fastbee.web.errors import ServiceException
    from fastbee.web.i18n import message

    deviceService = container.bean("com.fastbee.iot.service.IDeviceService")
    serialNumber = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils").parseSerialNumber(
        reportBo.topicName
    )
    device = deviceService.selectDeviceBySerialNumber(serialNumber)
    if device is None:  # Optional.ofNullable(device).orElseThrow(设备不存在)
        raise ServiceException(message("device.not.exist"))
    reportBo.productId = device.productId
    reportBo.serialNumber = serialNumber
    import fastbee.fastjson as fastjson

    try:
        # jsonProtocolService.decode: JSON.parseArray(data, ThingsModelSimpleItem)
        values = fastjson.parse_array(
            _to_string(reportBo.data or b""), "com.fastbee.common.core.thingsModel.ThingsModelSimpleItem"
        )
    except Exception as e:  # noqa: BLE001 -- catch (Exception e) of the decode
        raise ServiceException(message("protocol.data.parse.exception", f"{type(e).__name__}: {e}")) from e
    from fastbee.app.common.enums.topic_type import TopicType

    topicName = reportBo.topicName
    if not topicName.endswith(TopicType.PROPERTY_POST.topicSuffix) and not topicName.endswith(
        TopicType.PROPERTY_POST_SIMULATE.topicSuffix
    ):
        return  # handlerReportMessage: only the property posts go to the data handler
    log.debug(
        "dataHandler seam (R2): report not persisted, sn=%s, items=%s", serialNumber, values
    )


def _send_other_msg(reportBo) -> None:
    """MessageProducer.sendOtherMsg(reportBo): the device-other queue, consumed from R2 on."""
    log.debug("MessageProducer seam (R2): simulate report queued nowhere, sn=%s", reportBo.serialNumber)
