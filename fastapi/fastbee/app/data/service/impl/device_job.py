"""com.fastbee.data.service.impl.DeviceJob (springboot/fastbee-open-api/src/main/java/com/fastbee/data/service/impl/DeviceJob.java):
the component the scheduled device methods run on — the SIP device expiry and the device status
reconciliation the broker's session map is the truth for."""

from __future__ import annotations

import logging

from fastbee.app.common.enums.device_status import DeviceStatus
from fastbee.app.framework.mybatis.helper import data_base_helper as DataBaseHelper
from fastbee.app.iot.domain.device import Device
from fastbee.app.mqtt.manager.session_manger import SessionManger
from fastbee.app.sip.enums.device_channel_status import DeviceChannelStatus
from fastbee.web import container
from fastbee.web.errors import NullPointerException

log = logging.getLogger("fastbee.data.service.impl.DeviceJob")


def _npe(value) -> None:
    """A getter the Java code unboxes or dereferences without a null check."""
    if value is None:
        raise NullPointerException(None)


def _objects_equals(left, right) -> bool:
    """java.util.Objects.equals."""
    if left is None:
        return right is None
    return bool(left == right)


class DeviceJob:
    __java_name__ = "com.fastbee.data.service.impl.DeviceJob"

    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")  # noqa: N815
        self.sipDeviceMapper = container.bean("com.fastbee.sip.mapper.SipDeviceMapper")  # noqa: N815
        self.sipDeviceChannelMapper = container.bean(  # noqa: N815
            "com.fastbee.sip.mapper.SipDeviceChannelMapper"
        )
        self.mqttMessagePublish = container.bean("com.fastbee.mq.service.IMqttMessagePublish")  # noqa: N815
        self.enabled: bool = True

    def updateSipDeviceOnlineStatus(self, timeout: int | None) -> None:  # noqa: N802
        check_time_condition = DataBaseHelper.checkTime(timeout)
        devs = self.sipDeviceMapper.selectOfflineSipDevice(checkTimeCondition=check_time_condition)
        for item in devs:
            if not _objects_equals(item.deviceSipId, ""):
                # 更新iot设备状态
                dev = self.deviceService.selectDeviceBySerialNumber(item.deviceSipId)
                if dev is not None:
                    _npe(dev.status)  # getStatus() unboxed against 3
                    if dev.status == 3:
                        log.warning(
                            "定时任务：=>设备:%s 已经下线，设备超过%s秒没上线！",
                            item.deviceSipId,
                            timeout,
                        )
                        dev.status = 4
                        self.deviceService.updateDeviceStatusAndLocation(dev, "")
                # 更新通道状态
                channels = self.sipDeviceChannelMapper.selectSipDeviceChannelByDeviceSipId(item.deviceSipId)
                for citem in channels:
                    citem.status = DeviceChannelStatus.offline.getValue()
                    self.sipDeviceChannelMapper.updateSipDeviceChannel(citem)

    def syncDeviceStatus(self) -> None:  # noqa: N802
        """定期同步设备状态
         1.将异常在线设备变更为离线状态
         2.将离线设备但实际在线设备变更为在线"""
        if self.enabled:
            # 获取所有已激活并不是禁用的设备
            device_status_vo_list = self.deviceService.selectDeviceActive()
            if device_status_vo_list:
                for status_vo in device_status_vo_list:
                    session = SessionManger.getSession(status_vo.serialNumber)
                    device = Device()
                    device.serialNumber = status_vo.serialNumber
                    device.rssi = status_vo.rssi
                    device.productId = status_vo.productId
                    device.isShadow = status_vo.isShadow
                    _npe(status_vo.status)  # getStatus() unboxed against the enum's int
                    # 如果session中设备在线，数据库状态离线 ,则更新设备的状态为在线
                    if session is not None and status_vo.status == DeviceStatus.OFFLINE.type:
                        device.status = DeviceStatus.ONLINE.type
                        self.deviceService.updateDeviceStatus(device)
                        self.mqttMessagePublish.pushDeviceStatus(device, DeviceStatus.ONLINE)
                    if session is None and status_vo.status == DeviceStatus.ONLINE.type:
                        device.status = DeviceStatus.OFFLINE.type
                        self.deviceService.updateDeviceStatus(device)
                        self.mqttMessagePublish.pushDeviceStatus(device, DeviceStatus.OFFLINE)
