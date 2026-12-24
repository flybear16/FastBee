"""com.fastbee.iot.service.cache.impl.DeviceCacheImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/cache/impl/DeviceCacheImpl.java):
the device status a connect or disconnect writes: the Redis online sorted set, the 500 ms
sleep on the online path, and the database update with its device_log row."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import NullPointerException

log = logging.getLogger("fastbee.DeviceCacheImpl")


class DeviceCacheImpl:
    def __init__(self) -> None:
        # @Value("${server.device.platform.expried:120}")
        self.expireTime = int(settings.get("server.device.platform.expried", 120))  # noqa: N815
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")

    # /** 更新设备状态 */
    def updateDeviceStatusCache(self, dto) -> Any:  # noqa: N802
        from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
        from fastbee.app.common.enums.device_status import DeviceStatus
        from fastbee.app.common.utils.date_utils import getNowDate, getTimestampSeconds

        device = self.deviceService.selectDeviceBySerialNumber(dto.serialNumber)
        if dto.status == DeviceStatus.ONLINE:
            # /*redis设备在线列表*/
            self.redisCache.zSetAdd(RedisKeyBuilder.buildDeviceOnlineListKey(), dto.serialNumber, getTimestampSeconds())
            # 更新mysql的设备状态为在线，延时500ms解决状态同步问题
            try:
                time.sleep(0.5)  # Thread.sleep(500): 延迟一秒
            except KeyboardInterrupt:  # InterruptedException
                raise
            if device is None:  # device.setStatus on the null lookup
                raise NullPointerException(None)
            device.status = DeviceStatus.ONLINE.type
        else:
            # /*在redis设备在线列表移除设备*/
            self.redisCache.zRem(RedisKeyBuilder.buildDeviceOnlineListKey(), dto.serialNumber)
            # 更新一下mysql的设备状态为离线
            if device is None:
                raise NullPointerException(None)
            device.status = DeviceStatus.OFFLINE.type
        device.updateTime = getNowDate()
        self.deviceService.updateDeviceStatusAndLocation(device, dto.ip)
        return device

    # /** 批量更新redis缓存设备状态 */
    def updateBatchDeviceStatusCache(self, serialNumbers: list[str], status) -> None:  # noqa: N802, A002
        from fastbee.app.common.core.mq.device_status_bo import DeviceStatusBo

        if not serialNumbers:  # CollectionUtils.isEmpty(serialNumbers)
            return
        for serialNumber in serialNumbers:
            statusBo = DeviceStatusBo()
            statusBo.status = status
            statusBo.serialNumber = serialNumber
            self.updateDeviceStatusCache(statusBo)
