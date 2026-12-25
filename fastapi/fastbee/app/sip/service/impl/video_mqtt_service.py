"""com.fastbee.sip.service.impl.VideoMqttService (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/VideoMqttService.java)."""

from __future__ import annotations

import logging
from decimal import Decimal

from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
from fastbee.app.common.enums.topic_type import TopicType
from fastbee.app.iot.domain.device import Device
from fastbee.app.sip.model.sip_device_summary import SipDeviceSummary
from fastbee.fastjson import dumps as java_json_to_string
from fastbee.web import container
from fastbee.web.text import java_str

log = logging.getLogger("com.fastbee.sip.service.impl.VideoMqttService")


class VideoMqttService:
    def __init__(self) -> None:
        self.mqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")  # @Resource
        self.sipConfigService = container.bean("com.fastbee.sip.service.ISipConfigService")  # noqa: N806
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")  # noqa: N806
        self.topicsUtils = container.bean(  # noqa: N806  # @Resource
            "com.fastbee.common.utils.gateway.mq.TopicsUtils"
        )

    def publishInfo(self, device) -> None:  # noqa: N802
        # wifi信号:rssi
        # 固件版本,firmwareVersion
        # 设备状态,status // （1-未激活，2-禁用，3-在线，4-离线）
        # 用户Id,userId
        # 经度,longitude
        # 纬度,latitude
        # 设备摘要,可选（自定义配置信息）summary
        # 默认获取admin账号配置
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(device.deviceSipId)  # noqa: N806
        if sipConfig is not None:
            iotdevice = self.deviceMapper.selectDeviceBySerialNumber(device.deviceSipId)
            if iotdevice is None:
                iotdevice = Device()
                iotdevice.serialNumber = device.deviceSipId
                iotdevice.deviceName = device.deviceName
            iotdevice.productId = sipConfig.productId
            iotdevice.productName = device.model

            iotdevice.rssi = 0
            iotdevice.status = 3
            iotdevice.firmwareVersion = Decimal("1.0")  # BigDecimal.valueOf(1.0)
            iotdevice.networkIp = device.ip  # noqa: N806
            self.deviceMapper.updateDevice(iotdevice)
            deviceSummary = SipDeviceSummary()  # SipDeviceSummary(SipDevice)
            deviceSummary.manufacturer = device.manufacturer
            deviceSummary.firmware = device.firmware
            deviceSummary.transport = device.transport
            deviceSummary.streammode = device.streamMode
            deviceSummary.port = device.port
            deviceSummary.hostaddress = device.hostAddress
            iotdevice.summary = java_json_to_string(deviceSummary, class_names=False)
            productId = sipConfig.productId  # noqa: N806
            if productId is not None and productId != -1 and productId != 0:
                topic = self.topicsUtils.buildTopic(productId, device.deviceSipId, TopicType.DEV_INFO_POST)
                self.mqttClient.publish(1, False, topic, java_json_to_string(iotdevice, class_names=False))

    def publishStatus(self, device, deviceStatus: int) -> None:  # noqa: N802
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(device.deviceSipId)  # noqa: N806
        if sipConfig is not None:
            productId = sipConfig.productId  # noqa: N806
            if productId is not None and productId != -1 and productId != 0:
                isShadow = 0  # noqa: N806
                rssi = 0
                message = (
                    '{"status":'
                    + java_str(deviceStatus)
                    + ',"isShadow":'
                    + java_str(isShadow)
                    + ',"rssi":'
                    + java_str(rssi)
                    + "}"
                )
                topic = self.topicsUtils.buildTopic(
                    sipConfig.productId, device.deviceSipId, TopicType.STATUS_POST
                )
                log.info("topic:%s ", topic)
                self.mqttClient.publish(1, False, topic, message)
                # 更新数据库
                dev = self.deviceMapper.selectDeviceBySerialNumber(device.deviceSipId)
                if dev is not None and dev.status != deviceStatus:
                    dev.status = deviceStatus
                    self.deviceMapper.updateDeviceStatus(dev)

    def publishEvent(self, alarm) -> None:  # noqa: N802
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(alarm.deviceId)  # noqa: N806
        if sipConfig is not None:
            events: list[ThingsModelSimpleItem] = []
            method = str(alarm.alarmMethod) if alarm.alarmMethod is not None else None
            if method == "telAlarm":
                item = ThingsModelSimpleItem("telAlarm", "1", "")
                events.append(item)
            elif method == "devAlarm":
                item = ThingsModelSimpleItem("devAlarm", "1", "")
                info = alarm.info
                if info is not None and info.alarmType is not None:
                    item.setValue(info.alarmType)
                events.append(item)
            elif method == "smsAlarm":
                item = ThingsModelSimpleItem("smsAlarm", "1", "")
                events.append(item)
            elif method == "gpsAlarm":
                item = ThingsModelSimpleItem("gpsAlarm", "1", "")
                events.append(item)
            elif method == "videoAlarm":
                item = ThingsModelSimpleItem("videoAlarm", "1", "")
                info = alarm.info
                if info is not None and info.alarmType is not None:
                    item.setValue(info.alarmType)
                events.append(item)
            elif method == "devErrorAlarm":
                item = ThingsModelSimpleItem("devErrorAlarm", "1", "")
                info = alarm.info
                if info is not None and info.alarmType is not None:
                    item.setValue(info.alarmType)
                events.append(item)
            elif method == "other":
                item = ThingsModelSimpleItem("otherAlarm", "1", "")
                events.append(item)
            productId = sipConfig.productId  # noqa: N806
            if productId is not None and productId != -1 and productId != 0:
                topic = self.topicsUtils.buildTopic(
                    sipConfig.productId, alarm.deviceId, TopicType.DEV_EVENT_POST
                )
                self.mqttClient.publish(1, False, topic, java_json_to_string(events, class_names=False))

    def publishChannelsProperty(self, DeviceSipId: str, channels: list) -> None:  # noqa: N802, N803
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(DeviceSipId)  # noqa: N806
        if sipConfig is not None:
            thingsList: list[ThingsModelSimpleItem] = []
            item = ThingsModelSimpleItem()
            item.id = "channel"
            item.value = java_json_to_string(channels, class_names=False)
            thingsList.append(item)
            self.publishProperty(sipConfig.productId, DeviceSipId, thingsList, 0)

    def publishRecordsProperty(self, DeviceSipId: str, recordList) -> None:  # noqa: N802, N803
        sipConfig = self.sipConfigService.selectSipConfigBydeviceSipId(DeviceSipId)  # noqa: N806
        if sipConfig is not None:
            thingsList: list[ThingsModelSimpleItem] = []
            item = ThingsModelSimpleItem()
            item.id = "recordList"
            item.value = java_json_to_string(recordList, class_names=False)
            thingsList.append(item)
            self.publishProperty(sipConfig.productId, DeviceSipId, thingsList, 0)

    def publishProperty(
        self, productId: int | None, deviceNum: str, thingsList: list | None, delay: int
    ) -> None:  # noqa: N802
        pre = ""  # noqa: F841  # computed and left unused, as the Java method's is
        if delay > 0:
            pre = "$delayed/" + java_str(delay) + "/"  # noqa: F841  # left unused, as in Java
        if productId is not None and productId != -1 and productId != 0:
            topic = self.topicsUtils.buildTopic(productId, deviceNum, TopicType.DEV_PROPERTY_POST)
            if thingsList is None:
                self.mqttClient.publish(1, False, topic, "")
            else:
                self.mqttClient.publish(1, False, topic, java_json_to_string(thingsList, class_names=False))
