"""com.fastbee.sip.service.impl.SipDeviceServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/SipDeviceServiceImpl.java):

监控设备Service业务层处理."""

from __future__ import annotations

import logging

from fastbee.app.common.utils import date_utils
from fastbee.app.sip.domain.sip_device import SipDevice
from fastbee.app.sip.model.base_tree import BaseTree
from fastbee.web import container
from fastbee.web.errors import JavaError
from fastbee.web.text import java_parse_long, java_str

log = logging.getLogger("com.fastbee.sip.service.impl.SipDeviceServiceImpl")


class SipDeviceServiceImpl:
    def __init__(self) -> None:
        self.sipDeviceMapper = container.bean("com.fastbee.sip.mapper.SipDeviceMapper")
        self.sipDeviceChannelMapper = container.bean("com.fastbee.sip.mapper.SipDeviceChannelMapper")
        self.sipDeviceChannelService = container.bean("com.fastbee.sip.service.ISipDeviceChannelService")
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")

    def exists(self, sipId: str) -> bool:  # noqa: N803
        return self.sipDeviceMapper.selectSipDeviceBySipId(sipId) is not None

    def updateDevice(self, device: SipDevice) -> bool:  # noqa: N802
        devicetemp = self.sipDeviceMapper.selectSipDeviceBySipId(device.deviceSipId)
        if devicetemp is None:
            return self.sipDeviceMapper.insertSipDevice(device) > 0
        device.deviceId = devicetemp.deviceId
        return self.sipDeviceMapper.updateSipDevice(device) > 0

    def selectSipDeviceByDeviceId(self, deviceId: int | None) -> SipDevice | None:  # noqa: N802
        return self.sipDeviceMapper.selectSipDeviceByDeviceId(deviceId)

    def selectSipDeviceBySipId(self, sipId: str) -> SipDevice | None:  # noqa: N802, N803
        return self.sipDeviceMapper.selectSipDeviceBySipId(sipId)

    def selectSipDeviceList(self, sipDevice: SipDevice) -> list:  # noqa: N802
        return self.sipDeviceMapper.selectSipDeviceList(sipDevice)

    def selectSipDeviceChannelList(self, deviceId: str) -> list[BaseTree] | None:  # noqa: N802
        return self.sipDeviceChannelService.queryVideoDeviceTree(deviceId, None, False)

    def insertSipDevice(self, sipDevice: SipDevice) -> int:  # noqa: N802
        sipDevice.createTime = date_utils.getNowDate()
        return self.sipDeviceMapper.insertSipDevice(sipDevice)

    def updateSipDevice(self, sipDevice: SipDevice) -> int:  # noqa: N802
        sipDevice.updateTime = date_utils.getNowDate()
        return self.sipDeviceMapper.updateSipDevice(sipDevice)

    def updateSipDeviceStatus(self, sipDevice: SipDevice) -> int:  # noqa: N802
        sipDevice.updateTime = date_utils.getNowDate()
        return self.sipDeviceMapper.updateSipDeviceStatus(sipDevice)

    def deleteSipDeviceByDeviceIds(self, deviceIds: list) -> int:  # noqa: N802
        return self.sipDeviceMapper.deleteSipDeviceByDeviceIds(deviceIds)

    def deleteSipDeviceByDeviceId(self, deviceId: str) -> int:  # noqa: N802
        try:
            parsed = java_parse_long(deviceId)
        except ValueError as e:
            raise JavaError(java_str(e), "java.lang.NumberFormatException") from None
        return self.sipDeviceMapper.deleteSipDeviceByDeviceId(parsed)

    def deleteSipDeviceBySipId(self, SipId: str) -> int:  # noqa: N802, N803
        self.sipDeviceMapper.deleteSipDeviceByByDeviceSipId(SipId)
        return self.sipDeviceChannelMapper.deleteSipDeviceChannelByDeviceId(SipId)
