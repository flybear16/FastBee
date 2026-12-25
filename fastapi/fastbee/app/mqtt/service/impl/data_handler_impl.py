"""com.fastbee.mqtt.service.impl.DataHandlerImpl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/service/impl/DataHandlerImpl.java):
上报数据处理方法集合 — the report data into the device service (the value cache and the history
rows) and the front-end bridge push of what changed."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.DataHandlerImpl")


class DataHandlerImpl:
    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")  # noqa: N815
        self.eventLogService = container.bean("com.fastbee.iot.service.IEventLogService")  # noqa: N815
        self.messagePublish = container.bean("com.fastbee.mq.service.IMqttMessagePublish")  # noqa: N815
        self.remoteManager = container.bean("com.fastbee.mqtt.manager.MqttRemoteManager")  # noqa: N815
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")  # noqa: N815
        self.logService = container.bean("com.fastbee.iot.tsdb.service.ILogService")  # noqa: N815

    # /** 上报属性或功能处理 */
    def reportData(self, bo) -> None:  # noqa: N802, A002
        import fastbee.fastjson as fastjson

        try:
            thingsModelSimpleItems = bo.dataList
            if not bo.dataList or len(bo.dataList) == 0:
                # CollectionUtils.isEmpty or size == 0: parse the message text
                from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem

                thingsModelSimpleItems = fastjson.parse_array(bo.message, ThingsModelSimpleItem)
            from fastbee.app.common.core.thingsModel.things_model_values_input import ThingsModelValuesInput

            input = ThingsModelValuesInput()
            input.productId = bo.productId
            input.deviceNumber = str(bo.serialNumber).upper()
            input.thingsModelSimpleItem = thingsModelSimpleItems
            input.slaveId = bo.slaveId
            result = self.deviceService.reportDeviceThingsModelValue(input, bo.type, bo.isShadow)

            # 发送至前端
            from fastbee.app.mqtt.model.push_message_bo import PushMessageBo

            messageBo = PushMessageBo()
            messageBo.topic = self.topicsUtils.buildTopic(
                bo.productId, bo.serialNumber, _topic_type("WS_SERVICE_INVOKE")
            )
            messageBo.message = _simple_items_json(result)
            self.remoteManager.pushCommon(messageBo)
        except Exception as e:  # noqa: BLE001 -- catch (Exception e), logged and swallowed
            log.error("接收属性数据，解析数据时异常 message=%s,e=", str(e), exc_info=e)

    # /** 上报事件 */
    def reportEvent(self, bo) -> None:  # noqa: N802, A002
        import fastbee.fastjson as fastjson

        try:
            from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem

            thingsModelSimpleItems = fastjson.parse_array(bo.message, ThingsModelSimpleItem)
            device = self.deviceService.selectDeviceBySerialNumber(bo.serialNumber)
            results = []
            for i in range(len(thingsModelSimpleItems)):
                from fastbee.app.iot.domain.device_log import DeviceLog

                deviceLog = DeviceLog()  # noqa: N806
                deviceLog.deviceId = device.deviceId
                deviceLog.deviceName = device.deviceName
                deviceLog.logValue = thingsModelSimpleItems[i].value
                deviceLog.remark = thingsModelSimpleItems[i].remark
                deviceLog.serialNumber = device.serialNumber
                deviceLog.identify = thingsModelSimpleItems[i].id
                deviceLog.logType = 3
                deviceLog.isMonitor = 0
                deviceLog.userId = device.tenantId
                deviceLog.userName = device.tenantName
                deviceLog.tenantId = device.tenantId
                deviceLog.tenantName = device.tenantName
                deviceLog.createBy = device.createBy
                deviceLog.createTime = _now_date()
                # 1=影子模式，2=在线模式，3=其他
                deviceLog.mode = 2
                results.append(deviceLog)
            for deviceLog in results:
                self.logService.saveDeviceLog(deviceLog)
        except Exception as e:  # noqa: BLE001 -- catch (Exception e), logged and swallowed
            log.error("接收事件，解析数据时异常 message=%s", str(e))

    # /** 上报设备信息 */
    def reportDevice(self, bo) -> None:  # noqa: N802, A002
        import fastbee.fastjson as fastjson
        from fastbee.app.iot.domain.device import Device
        from fastbee.web.errors import ServiceException

        try:
            # 设备实体
            deviceEntity = self.deviceService.selectDeviceBySerialNumber(bo.serialNumber)  # noqa: N806
            # 上报设备信息
            device = fastjson.loads(bo.message, Device)
            device.productId = bo.productId
            device.serialNumber = bo.serialNumber
            self.deviceService.reportDevice(device, deviceEntity)
            # 发布设备状态
            self.messagePublish.publishStatus(
                bo.productId, bo.serialNumber, 3, deviceEntity.isShadow, device.rssi
            )
        except Exception as e:  # noqa: BLE001
            log.error("接收设备信息，解析数据时异常 message=%s", str(e))
            raise ServiceException(str(e) or type(e).__name__, 1) from e


def _topic_type(name: str):
    from fastbee.app.common.enums.topic_type import TopicType

    return getattr(TopicType, name)


def _now_date():
    from fastbee.app.common.utils.date_utils import getNowDate

    return getNowDate()


def _simple_items_json(items) -> str:
    """JSON.toJSONString(List<ThingsModelSimpleItem>): fastjson2 reads the getters of the class
    (id, value, ts, slaveId, remark, timestamp, isBit), sorts them alphabetically and leaves the
    null properties out — an item nobody stamped through its setter has no ts.  A ts carries the
    @JsonFormat pattern in the GMT+8 the annotation names, which is the application timezone
    both instances run."""
    from fastbee.app.common.core.thingsModel.things_model_simple_item import fastjson_items_text

    return fastjson_items_text(items)
