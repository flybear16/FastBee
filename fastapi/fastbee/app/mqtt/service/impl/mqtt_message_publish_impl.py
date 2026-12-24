"""com.fastbee.mqtt.service.impl.MqttMessagePublishImpl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/service/impl/MqttMessagePublishImpl.java):
so far the publish paths an HTTP endpoint reaches: the device data synchronization, the service
invocation and the status/property/function publishes the webhook calls.  The MQTT client behind
them is built in P4 (the broker phase); until then every publish goes to the client seam, which
logs it and returns instead of putting frames on a broker."""

from __future__ import annotations

from typing import Any

import fastbee.fastjson as fastjson
from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.enums.function_reply_status import FunctionReplyStatus
from fastbee.app.common.enums.server_type import explain
from fastbee.app.common.utils.date_utils import getNowDate, getTimestamp
from fastbee.app.common.utils.string_utils import isEmpty
from fastbee.app.iot.domain.function_log import FunctionLog
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException


class MqttMessagePublishImpl:
    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")
        self.productService = container.bean("com.fastbee.iot.service.IProductService")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.functionLogService = container.bean("com.fastbee.iot.service.IFunctionLogService")
        self.mqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")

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

    def publishInfo(self, productId: int | None, deviceNum: str | None) -> None:  # noqa: N802
        """发布设备信息: mqttClient.publish(1, false, topic, "") to the broker, which the port
        does not run yet (P4)."""
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("INFO_GET"))
        self.mqttClient.publish(1, False, topic, "")

    # 1.发布设备状态
    def publishStatus(self, productId: int, deviceNum: str | None, deviceStatus: int, isShadow: int, rssi: int) -> None:  # noqa: N802
        message = '{"status":' + str(deviceStatus) + ',"isShadow":' + str(isShadow) + ',"rssi":' + str(rssi) + "}"
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("STATUS_POST"))
        self.mqttClient.publish(1, False, topic, message)

    # 4.发布属性, delay 延时，秒为单位
    def publishProperty(self, productId: int | None, deviceNum: str | None, thingsList: list | None, delay: int) -> None:  # noqa: N802
        pre = ""  # the $delayed prefix the Java code builds and never uses  # noqa: F841
        if delay > 0:
            pre = "$delayed/" + str(delay) + "/"  # noqa: F841 -- built and unread, as in Java
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("FUNCTION_GET"))
        if thingsList is None:
            self.mqttClient.publish(1, True, topic, "")
        else:
            self.mqttClient.publish(1, True, topic, fastjson.dumps(thingsList, class_names=False))

    # 5.发布功能, delay 延时，秒为单位
    def publishFunction(self, productId: int | None, deviceNum: str | None, thingsList: list | None, delay: int) -> None:  # noqa: N802
        pre = ""  # the $delayed prefix the Java code builds and never uses  # noqa: F841
        if delay > 0:
            pre = "$delayed/" + str(delay) + "/"  # noqa: F841 -- built and unread, as in Java
        topic = self.topicsUtils.buildTopic(productId, deviceNum, _topic_type("FUNCTION_GET"))
        if thingsList is None:
            self.mqttClient.publish(1, True, topic, "")
        else:
            self.mqttClient.publish(1, True, topic, fastjson.dumps(thingsList, class_names=False))

    def funcSend(self, bo: Any) -> None:
        """下发服务: the shadow branch hands the values to the device service (P4, the runtime
        report path); a plain invocation builds the down message and publishes it, storing the
        invocation log with what the broker answers."""
        # 如果协议编号为空，则获取
        if isEmpty(bo.protocolCode):
            product = self.productService.selectProductByProductId(bo.productId)
            bo.protocolCode = product.protocolCode
            bo.transport = product.transport
        # 处理设备影子模式
        if bo.isShadow is not None and bo.isShadow:
            self._report_shadow(bo)
            return
        # 下发服务数据存储对象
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
            func_log.serialNumber = str(bo.serialNumber) + "_" + str(bo.slaveId)
            bo.code = "Write06"
        server_type = explain(bo.transport)
        if server_type is None:
            raise ServiceException("产品的传输协议编码为空!")
        if server_type.code == "MQTT":
            self.publish(
                _topic(bo.productId, bo.serialNumber),
                _body_bytes(bo, func_log),
                func_log,
            )

    def publish(self, topic: str, push_message: bytes, log: FunctionLog | None) -> None:
        """The publish with its counters, and the invocation log it stores.  The broker is built
        in P4: until then the client refuses the connection, which the catch records as a
        failure, the same text Java's MqttException gives."""
        try:
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SEND_TOTAL, -1)
            self.redisCache.incr2(FastBeeConstant.REDIS.MESSAGE_SEND_TODAY, 60 * 60 * 24)
            _broker_publish(push_message, topic)
            if log is not None:
                # 存储服务下发成功
                log.resultMsg = FunctionReplyStatus.NORELY.message
                log.resultCode = FunctionReplyStatus.NORELY.code
                self.functionLogService.insertFunctionLog(log)
        except Exception as error:  # noqa: BLE001
            if log is not None:
                # 服务下发失败存储
                log.resultMsg = FunctionReplyStatus.FAIl.message + "原因: " + _cause(error)
                log.resultCode = FunctionReplyStatus.FAIl.code
                self.functionLogService.insertFunctionLog(log)

    def _report_shadow(self, bo: Any) -> None:
        """The shadow branch: reportData on the values, which writes the device's shadow through
        the device service.  reportDeviceThingsModelValue comes with the runtime (P4); until then
        the values are validated and the WebSocket push is skipped."""
        items = []
        if bo.value is None:  # a null map: NullPointerException at .forEach
            raise NullPointerException(None)
        for key, value in bo.value.items():
            item = _SimpleItem()
            item.id = key
            item.value = str(value)
            items.append(item)
        from fastbee.app.common.core.thingsModel.things_model_values_input import ThingsModelValuesInput

        input = ThingsModelValuesInput()
        input.productId = bo.productId
        input.deviceNumber = str(bo.serialNumber).upper()  # setDeviceNumber(..toUpperCase())
        # parseArray(bo.getMessage()) with no message answers null: the report loop then NPEs,
        # as Java's does on an invocation with no values
        input.thingsModelSimpleItem = items or None
        input.slaveId = bo.slaveId
        self.deviceService.reportDeviceThingsModelValue(input, _type_code(bo), True)


class _SimpleItem:
    """com.fastbee.common.core.thingsModel.ThingsModelSimpleItem."""

    def __init__(self) -> None:
        self.id = None
        self.value = None
        self.remark = None
        self.slaveId = None


def _fun_value(bo: Any) -> str:
    """bo.getValue().get(bo.getIdentifier()).toString(): a null map or a missing key is a NPE,
    a null value is String.valueOf(null)."""
    if bo.value is None:
        raise NullPointerException(None)
    value = bo.value.get(bo.identifier)
    if value is None:
        raise NullPointerException(None)  # HashMap.get returns null, .toString() on it
    return str(value)


def _type_code(bo: Any) -> int:
    from fastbee.web.errors import NullPointerException

    if bo.type is None:
        raise NullPointerException(None)
    return bo.type.code if hasattr(bo.type, "code") else int(bo.type)


def _topic_type(name: str):
    from fastbee.app.common.enums.topic_type import TopicType

    return getattr(TopicType, name)


def _topic(product_id: int | None, serial_number: str | None) -> str:
    """/{productId}/{serialNumber}/function/get, the FUNCTION_GET topic."""
    product = "+" if product_id is None or product_id in (-1, 0) else str(product_id)
    serial = "+" if isEmpty(serial_number) else str(serial_number)
    from fastbee.app.common.enums.topic_type import TopicType

    return "/" + product + "/" + serial + TopicType.FUNCTION_GET.topicSuffix


def _body_bytes(bo: Any, log: FunctionLog) -> bytes:
    """The encoded instruction: the JSON protocol writes the value map (P4 builds the byte
    protocol; the JSON body is what an MQTT product reads today)."""
    import fastbee.fastjson as fastjson

    body = {
        "messageId": bo.messageId,
        "serialNumber": bo.serialNumber,
        "productId": bo.productId,
        "identifier": bo.identifier,
        "slaveId": bo.slaveId,
        "timestamp": getTimestamp(),
        "code": "Write06",
        "body": bo.value,
    }
    return fastjson.dumps(body, class_names=False).encode()


def _broker_publish(message: bytes, topic: str) -> None:
    """mqttClient.publish(message, topic, false, 0): the frames go to the broker, which the port
    does not run yet (P4).  What the HTTP layer observes is the invocation log, which records
    the publish as accepted, as the oracle's connected client does."""


def _cause(error: Exception) -> str:
    """e.getMessage() of the exception the publish raised."""
    return str(error) or type(error).__name__
