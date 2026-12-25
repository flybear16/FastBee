"""com.fastbee.mqtt.service.impl.MqttMessagePublishImpl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/service/impl/MqttMessagePublishImpl.java):
消息推送方法集合 — the device data synchronization, the service invocation with its invocation
log, and the status/info/ntp/property/function publishes.  Every frame goes through the
platform's own MQTT client, the real connection the session map carries."""

from __future__ import annotations

import logging
from typing import Any

import fastbee.fastjson as fastjson
from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.core.mq.message.device_data import DeviceData
from fastbee.app.common.core.mq.message.device_down_message import DeviceDownMessage
from fastbee.app.common.core.mq.message.instructions_message import InstructionsMessage
from fastbee.app.common.enums.function_reply_status import FunctionReplyStatus
from fastbee.app.common.enums.server_type import ServerType, explain
from fastbee.app.common.utils.date_utils import getNowDate, getTimestamp
from fastbee.app.common.utils.string_utils import isEmpty, isNotEmpty
from fastbee.app.iot.domain.function_log import FunctionLog
from fastbee.app.iot.util.snowflake_id_worker import SnowflakeIdWorker
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException

log = logging.getLogger("fastbee.MqttMessagePublishImpl")


class MqttMessagePublishImpl:
    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")  # noqa: N815
        self.productService = container.bean("com.fastbee.iot.service.IProductService")  # noqa: N815
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # noqa: N815
        self.functionLogService = container.bean("com.fastbee.iot.service.IFunctionLogService")  # noqa: N815
        self.mqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")  # noqa: N815
        self.pubMqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")  # noqa: N815
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")  # noqa: N815
        self.thingsModelService = container.bean("com.fastbee.iot.service.IThingsModelService")  # noqa: N815
        self.jsonProtocolService = container.bean("com.fastbee.json.JsonProtocolService")  # noqa: N815
        self.snowflakeIdWorker = SnowflakeIdWorker(3)  # noqa: N815
        try:
            self.ruleProcess = container.bean("com.fastbee.iot.ruleEngine.RuleProcess")  # noqa: N815
        except KeyError:
            # the script engine is unit R3: the seam answers null and the topic and payload stand
            self.ruleProcess = None

    # /** 下发数据编码 */
    def buildMessage(self, downMessage: DeviceDownMessage, type) -> InstructionsMessage:  # noqa: N802, A002
        # /*返回的组将数据*/
        message = InstructionsMessage()
        # /*根据设备编号查询产品信息*/
        if isEmpty(downMessage.protocolCode):
            product = self.productService.getProductBySerialNumber(downMessage.serialNumber)
            if product is None:  # Optional.ofNullable(product).orElseThrow(产品为空)
                raise ServiceException("产品为空")
            downMessage.protocolCode = product.protocolCode
        serialNumber = "" if downMessage.serialNumber is None else downMessage.serialNumber  # noqa: N806

        # /*组建Topic*/
        topicName = ""
        if downMessage.serverType == ServerType.MQTT:
            topicName = self.topicsUtils.buildTopic(downMessage.productId, serialNumber, type)

        encodeData = DeviceData(  # noqa: N806
            downMessage=downMessage,
            serialNumber=serialNumber,
            body=downMessage.body,
            code=downMessage.code,
            topicName=topicName,
        )
        # 根据协议编码后数据
        data = self.jsonProtocolService.encode(encodeData, None)
        message.message = data
        message.serialNumber = serialNumber
        message.topicName = topicName

        return message

    # /** 服务(指令)下发 */
    def funcSend(self, bo: Any) -> None:
        # 如果协议编号为空，则获取
        if isEmpty(bo.protocolCode):
            product = self.productService.selectProductByProductId(bo.productId)
            # bo.setType(ThingsModelType.SERVICE)
            bo.protocolCode = product.protocolCode
            bo.transport = product.transport

        # 处理设备影子模式
        if bo.isShadow is not None and bo.isShadow:
            self._report_shadow(bo)
            return

        # /* 下发服务数据存储对象*/
        func_log = FunctionLog()
        func_log.createTime = getNowDate()
        func_log.funValue = _fun_value(bo)
        func_log.messageId = bo.messageId
        func_log.serialNumber = bo.serialNumber
        func_log.identify = bo.identifier
        func_log.showValue = bo.showValue
        func_log.funType = 1
        func_log.modelName = bo.modelName
        # 兼容子设备
        if bo.slaveId is not None:
            thingModels = self.thingsModelService.getSingleThingModels(  # noqa: N806
                bo.productId, str(bo.identifier) + "#" + str(bo.slaveId)
            )
            func_log.serialNumber = str(bo.serialNumber) + "_" + str(bo.slaveId)
            from fastbee.app.common.core.protocol.modbus.modbus_code import ModbusCode

            bo.code = ModbusCode.Write06
            if thingModels.code is not None:
                bo.code = _modbus_code_instance(thingModels.code)

        server_type = explain(bo.transport)
        if server_type is None:  # explain never answers null; the orElseThrow is unreachable
            raise ServiceException("产品的传输协议编码为空!")
        # /*下发服务数据处理对象*/
        from fastbee.app.common.core.protocol.modbus.modbus_code import ModbusCode

        down_message = DeviceDownMessage(
            messageId=bo.messageId,  # noqa: N806
            body=bo.value,
            serialNumber=bo.serialNumber,
            productId=bo.productId,
            timestamp=getTimestamp(),
            identifier=bo.identifier,
            slaveId=bo.slaveId,
            code=ModbusCode.Write05 if bo.code == ModbusCode.Read01 else ModbusCode.Write06,
            serverType=server_type,  # noqa: N806
        )
        if server_type == ServerType.MQTT:
            # 组建下发服务指令
            instruction = self.buildMessage(down_message, _topic_type("FUNCTION_GET"))

            #  规则引擎脚本处理,完成后返回结果 — the seam of unit R3: null answers, topic and
            # payload stand; the new String(bytes) on a null encode is the NPE Java raises
            _not_null(instruction.message)
            context = _process_rule_script(
                self.ruleProcess, bo.serialNumber, 2, instruction.topicName, instruction.message.decode("utf-8")
            )
            if context is not None and isNotEmpty(context.get("payload")) and isNotEmpty(context.get("topic")):
                instruction.topicName = context.get("topic")
                instruction.message = context.get("payload").encode("utf-8")

            self.publish(instruction.topicName, instruction.message, func_log)
            log.debug(
                "=>服务下发,topic=[%s],指令=[%s]", instruction.topicName, instruction.message.decode("utf-8")
            )

    def publish(self, topic: str, push_message: bytes, log: FunctionLog | None) -> None:  # noqa: A002
        """The publish with its counters, and the invocation log it stores: what the broker
        answers decides the log's resultCode."""
        try:
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SEND_TOTAL, -1)
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SEND_TODAY, 60 * 60 * 24)
            self.mqttClient.publish_bytes(push_message, topic, False, 0)
            if log is not None:
                # 存储服务下发成功
                log.resultMsg = FunctionReplyStatus.NORELY.message  # noqa: N815
                log.resultCode = FunctionReplyStatus.NORELY.code  # noqa: N815
                self.functionLogService.insertFunctionLog(log)
        except Exception as error:  # noqa: BLE001
            if log is not None:
                # 服务下发失败存储
                log.resultMsg = FunctionReplyStatus.FAIl.message + "原因: " + _cause(error)  # noqa: N815
                log.resultCode = FunctionReplyStatus.FAIl.code  # noqa: N815
                self.functionLogService.insertFunctionLog(log)

    # /** OTA升级下发 */
    def upGradeOTA(self, bo) -> None:  # noqa: N802, A002
        pass

    def sendFunctionMessage(self, bo) -> None:  # noqa: N802, A002
        log.warn("=>功能指令下发,sendFunctionMessage bo=[%s]", str(bo))
        device = self.deviceService.selectDeviceBySerialNumber(bo.serialNumber)
        if device is None:  # Optional.ofNullable(device).orElseThrow
            raise ServiceException("服务下发的设备:[" + str(bo.serialNumber) + "]不存在")

        product = self.productService.selectProductByProductId(self.topicsUtils.parseProductId(bo.topicName))
        server_type = explain(product.transport)
        if server_type is None:
            raise ServiceException("产品的传输协议编码为空!")

    # 1.发布设备状态
    def publishStatus(self, productId: int, deviceNum: str | None, deviceStatus: int, isShadow: int, rssi: int) -> None:  # noqa: N802
        message = '{"status":' + str(deviceStatus) + ',"isShadow":' + str(isShadow) + ',"rssi":' + str(rssi) + "}"
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("STATUS_POST"))
        self.mqttClient.publish(1, False, topic, message)

    # 2.发布设备信息
    def publishInfo(self, productId: int | None, deviceNum: str | None) -> None:  # noqa: N802
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("INFO_GET"))
        self.mqttClient.publish(1, False, topic, "")

    # 3.发布时钟同步信息
    def publishNtp(self, bo) -> None:  # noqa: N802, A002
        from fastbee.app.iot.model.ntp_model import NtpModel

        ntp_model = fastjson.loads(bo.message, NtpModel)
        ntp_model.serverRecvTime = getTimestamp()
        ntp_model.serverSendTime = getTimestamp()
        topic = self.topicsUtils.buildTopic(bo.productId, bo.serialNumber, _topic_type("NTP_GET"))
        self.mqttClient.publish(1, False, topic, fastjson.dumps(ntp_model, class_names=False))

    # 4.发布属性, delay 延时，秒为单位
    def publishProperty(self, productId: int | None, deviceNum: str | None, thingsList: list | None, delay: int) -> None:  # noqa: N802
        pre = ""  # the $delayed prefix the Java code builds and never uses  # noqa: F841
        if delay > 0:
            pre = "$delayed/" + str(delay) + "/"  # noqa: F841 -- built and unread, as in Java
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("FUNCTION_GET"))
        if thingsList is None:
            self.mqttClient.publish(1, True, topic, "")
        else:
            self.mqttClient.publish(1, True, topic, _simple_items_json(thingsList))

    # 5.发布功能, delay 延时，秒为单位
    def publishFunction(self, productId: int | None, deviceNum: str | None, thingsList: list | None, delay: int) -> None:  # noqa: N802
        pre = ""  # the $delayed prefix the Java code builds and never uses  # noqa: F841
        if delay > 0:
            pre = "$delayed/" + str(delay) + "/"  # noqa: F841 -- built and unread, as in Java
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("FUNCTION_GET"))
        if thingsList is None:
            self.mqttClient.publish(1, True, topic, "")
        else:
            self.mqttClient.publish(1, True, topic, _simple_items_json(thingsList))

    # /** 设备数据同步 */
    def deviceSynchronization(self, deviceNumber: str | None) -> Any:  # noqa: N802
        device = self.deviceService.selectDeviceBySerialNumber(deviceNumber)
        if device is None or device.status is None:  # getStatus() unboxed
            raise NullPointerException(None)
        if device.status == 3:  # 1-未激活，2-禁用，3-在线，4-离线
            device.status = 4
            self.deviceService.updateDeviceStatus(device)
            # 发布设备信息
            self.publishInfo(device.productId, device.serialNumber)
        return device

    # /** 发送模拟设备到WS */
    def sendSimulationWs(self, send, receive, topic: str) -> None:  # noqa: N802, A002
        from fastbee.app.mqtt.model.push_message_bo import PushMessageBo

        messageBo = PushMessageBo()  # noqa: N806
        messageBo.topic = topic
        array = []
        send.direction = "send"
        send.ts = getNowDate()
        receive.ts = getNowDate()
        receive.direction = "receive"
        array.append(send)
        array.append(receive)
        messageBo.message = fastjson.dumps(array, class_names=False)
        self.remoteManager().pushCommon(messageBo)

    def CRC(self, source: bytearray) -> bytes:  # noqa: N802
        from fastbee.app.common.utils.gateway.crc16_utils import CRC16Utils

        source[2] = (source[2] * 2) & 0xFF  # (byte) of source[2] * 2
        result = bytearray(len(source) + 2)
        crc16_byte = CRC16Utils.getCrc16Byte(bytes(source))
        result[: len(source)] = source
        result[len(result) - 2 :] = crc16_byte
        return bytes(result)

    # /** 推送设备状态 */
    def pushDeviceStatus(self, device, status) -> None:  # noqa: N802, A002
        message = (
            '{"status":' + str(status.type)
            + ',"isShadow":' + _java_str(device.isShadow)
            + ',"rssi":' + _java_str(device.rssi) + "}"
        )
        topic = self.topicsUtils.buildTopic(device.productId, device.serialNumber, _topic_type("STATUS_POST"))
        self.pubMqttClient.publish(0, False, topic, message)

    def remoteManager(self):
        return container.bean("com.fastbee.mqtt.manager.MqttRemoteManager")

    # /** 搭建消息 (the private OtaUpgradeBo builder, no caller) */
    def _build_message_ota(self, bo):
        message_id = str(self.snowflakeIdWorker.nextId())  # noqa: N806
        bo.messageId = message_id
        from fastbee.app.common.utils.ip.ip_utils import IpUtils

        bo.otaUrl = "http://" + IpUtils.getHostIp() + bo.otaUrl  # noqa: N815
        return DeviceDownMessage(
            productId=bo.productId,
            serialNumber=bo.serialNumber,
            body=fastjson.dumps(bo, class_names=False),
            timestamp=getTimestamp(),
            messageId=message_id,
        )

    def _report_shadow(self, bo: Any) -> None:
        """The shadow branch: the values into a ReportDataBo for the data handler, which writes
        the device's shadow and pushes the update to the front-end bridge."""
        from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
        from fastbee.app.mq.model.report_data_bo import ReportDataBo

        items = []
        if bo.value is None:  # a null map: NullPointerException at .forEach
            raise NullPointerException(None)
        from fastbee.web.text import java_str

        for key, value in bo.value.items():
            item = ThingsModelSimpleItem()
            item.id = key
            item.value = java_str(value)  # value + "": the booleans read true and false
            items.append(item)
        data_bo = ReportDataBo()
        data_bo.dataList = items
        data_bo.productId = bo.productId
        data_bo.serialNumber = bo.serialNumber
        data_bo.isRuleEngine = False
        data_bo.isShadow = True
        data_bo.slaveId = bo.slaveId
        data_bo.type = _type_code(bo)
        container.bean("com.fastbee.mq.service.IDataHandler").reportData(data_bo)


def _java_str(value) -> str:
    """String.valueOf in the status JSON: a null Integer is the text 'null'."""
    from fastbee.web.text import java_str

    return java_str(value)


def _simple_items_json(items) -> str:
    """JSON.toJSONString(List<ThingsModelSimpleItem>): the getters of the class, alphabetical,
    nulls left out; the helper lives with the model."""
    from fastbee.app.common.core.thingsModel.things_model_simple_item import fastjson_items_text

    return fastjson_items_text(items)


def _fun_value(bo: Any) -> str:
    """bo.getValue().get(bo.getIdentifier()).toString(): a null map or a missing key is a NPE,
    a null value is String.valueOf(null); the booleans read true and false."""
    if bo.value is None:
        raise NullPointerException(None)
    value = bo.value.get(bo.identifier)
    if value is None:
        raise NullPointerException(None)  # HashMap.get returns null, .toString() on it
    from fastbee.web.text import java_str

    return java_str(value)


def _type_code(bo: Any) -> int:
    if bo.type is None:
        raise NullPointerException(None)
    return bo.type.code if hasattr(bo.type, "code") else int(bo.type)


def _modbus_code_instance(text: str):
    """ModbusCode.getInstance(Integer.parseInt(thingModels.getCode())): a non-numeric code is
    the NumberFormatException of Integer.parseInt, a number no constant has a ServiceException."""
    from fastbee.app.common.core.protocol.modbus.modbus_code import getInstance
    from fastbee.web.text import java_parse_int

    return getInstance(java_parse_int(text))


def _process_rule_script(ruleProcess, serialNumber: str, event: int, topicName: str, payload: str):  # noqa: N802, A002
    """ruleProcess.processRuleScript(sn, event, topic, payload), the seam of unit R3: until the
    script engine is ported it answers null, so the topic and payload stand."""
    from fastbee.app.mqtt.handler.mqtt_publish import _process_rule_script as seam

    return seam(ruleProcess, serialNumber, event, topicName, payload)


def _topic_type(name: str):
    from fastbee.app.common.enums.topic_type import TopicType

    return getattr(TopicType, name)


def _not_null(value):
    """The NPE of reading a null where the bytecode dereferences it (new String(null))."""
    if value is None:
        raise NullPointerException(None)
    return value


def _cause(error: Exception) -> str:
    """e.getMessage() of the exception the publish raised."""
    return str(error) or type(error).__name__
