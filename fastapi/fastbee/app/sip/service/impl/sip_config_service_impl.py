"""com.fastbee.sip.service.impl.SipConfigServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/SipConfigServiceImpl.java):

sip系统配置Service业务层处理."""

from __future__ import annotations

import logging

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.utils import date_utils
from fastbee.app.sip.conf.sys_sip_config import SysSipConfig
from fastbee.app.sip.domain.sip_config import SipConfig
from fastbee.web import container
from fastbee.web.errors import NullPointerException

log = logging.getLogger("com.fastbee.sip.service.impl.SipConfigServiceImpl")

REDIS = FastBeeConstant.REDIS


class SipConfigServiceImpl:
    def __init__(self) -> None:
        self.sipConfigMapper = container.bean("com.fastbee.sip.mapper.SipConfigMapper")
        self.deviceMapper = container.bean("com.fastbee.iot.mapper.DeviceMapper")
        self.sysSipConfig = container.bean("com.fastbee.sip.conf.SysSipConfig")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def updateDefaultSipConfig(self, sipConfig: SipConfig) -> None:  # noqa: N802
        if sipConfig.enabled is None:  # sipConfig.getEnabled()==1 unboxes a null Integer
            raise NullPointerException()
        defConfig = SysSipConfig()
        defConfig.enabled = sipConfig.enabled == 1
        defConfig.ip = sipConfig.ip
        defConfig.port = sipConfig.port
        defConfig.domain = sipConfig.domain
        defConfig.id = sipConfig.serverSipid
        defConfig.password = sipConfig.password
        self.redisCache.setCacheObject(REDIS.DEFAULT_SIP_CONFIG, defConfig)

    def GetDefaultSipConfig(self) -> SipConfig:  # noqa: N802
        temp = self.redisCache.getCacheObject(REDIS.DEFAULT_SIP_CONFIG)
        sipConfig = SipConfig()
        if temp is None:
            defConfig = SysSipConfig()
            defConfig.enabled = self.sysSipConfig.enabled
            defConfig.ip = self.sysSipConfig.ip
            defConfig.port = self.sysSipConfig.port
            defConfig.domain = self.sysSipConfig.domain
            defConfig.id = self.sysSipConfig.id
            defConfig.password = self.sysSipConfig.password
            self.redisCache.setCacheObject(REDIS.DEFAULT_SIP_CONFIG, defConfig)
            sipConfig.enabled = 1 if self.sysSipConfig.enabled else 0
            sipConfig.ip = self.sysSipConfig.ip
            sipConfig.port = self.sysSipConfig.port
            sipConfig.domain = self.sysSipConfig.domain
            sipConfig.serverSipid = self.sysSipConfig.id
            sipConfig.password = self.sysSipConfig.password
        elif isinstance(temp, SipConfig):
            sipConfig = temp
            self.updateDefaultSipConfig(temp)
        elif isinstance(temp, SysSipConfig):
            temp2 = temp
            sipConfig.enabled = 1 if temp2.enabled else 0
            sipConfig.ip = temp2.ip
            sipConfig.port = temp2.port
            sipConfig.domain = temp2.domain
            sipConfig.serverSipid = temp2.id
            sipConfig.password = temp2.password
        return sipConfig

    def selectSipConfigByProductId(self, productId: int | None) -> SipConfig | None:  # noqa: N802
        """查询产品下第一条sip系统配置"""
        return self.sipConfigMapper.selectSipConfigByProductId(productId)

    def selectSipConfigBydeviceSipId(self, deviceSipId: str) -> SipConfig | None:  # noqa: N802
        device = self.deviceMapper.selectDeviceBySerialNumber(deviceSipId)
        if device is not None:
            return self.sipConfigMapper.selectSipConfigByProductId(device.productId)
        return self.GetDefaultSipConfig()

    def insertSipConfig(self, sipConfig: SipConfig) -> int:  # noqa: N802
        sipConfig.createTime = date_utils.getNowDate()
        if sipConfig.isdefault is not None and sipConfig.isdefault == 1:
            self.sipConfigMapper.resetDefaultSipConfig()
            self.updateDefaultSipConfig(sipConfig)
        return self.sipConfigMapper.insertSipConfig(sipConfig)

    def updateSipConfig(self, sipConfig: SipConfig) -> int:  # noqa: N802
        sipConfig.updateTime = date_utils.getNowDate()
        if sipConfig.isdefault is not None and sipConfig.isdefault == 1:
            self.sipConfigMapper.resetDefaultSipConfig()
            self.updateDefaultSipConfig(sipConfig)
        return self.sipConfigMapper.updateSipConfig(sipConfig)

    def syncSipConfig(self, sipConfig: SysSipConfig) -> None:  # noqa: N802
        lst = self.sipConfigMapper.selectSipConfigList(SipConfig())
        for config in lst:
            config.ip = sipConfig.ip
            config.port = sipConfig.port
            self.sipConfigMapper.updateSipConfig(config)
        self.GetDefaultSipConfig()

    def deleteSipConfigByIds(self, ids: list) -> int:  # noqa: N802
        return self.sipConfigMapper.deleteSipConfigByIds(ids)

    def deleteSipConfigByProductIds(self, productIds: list) -> int:  # noqa: N802
        return self.sipConfigMapper.deleteSipConfigByProductId(productIds)
