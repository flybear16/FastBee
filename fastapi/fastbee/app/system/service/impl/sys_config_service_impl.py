"""com.fastbee.system.service.impl.SysConfigServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysConfigServiceImpl.java).

The parameter table is cached in Redis under sys_config:<key>: loaded at start-up
(loadingConfigCache, @PostConstruct), written on every insert or update, read before the table,
and cleared and rebuilt by resetConfigCache.
"""

from __future__ import annotations

from fastbee.app.common.constant.cache_constants import SYS_CONFIG_KEY
from fastbee.app.common.constant.user_constants import NOT_UNIQUE, UNIQUE, YES
from fastbee.app.common.utils import convert, string_utils
from fastbee.app.system.domain.sys_config import SysConfig
from fastbee.web import container
from fastbee.web.errors import ServiceException
from fastbee.web.text import java_str

to_str = convert.to_str  # the framework code imported this name before the full port
to_bool = convert.to_bool


class SysConfigServiceImpl:
    def __init__(self) -> None:
        self.configMapper = container.bean("com.fastbee.system.mapper.SysConfigMapper")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def init(self) -> None:
        self.loadingConfigCache()

    def selectConfigById(self, configId: int) -> SysConfig | None:
        config = SysConfig()
        config.configId = configId
        return self.configMapper.selectConfig(config)

    def selectConfigByKey(self, configKey: str | None) -> str | None:
        configValue = convert.to_str(self.redisCache.getCacheObject(self.getCacheKey(configKey)))
        if string_utils.isNotEmpty(configValue):
            return configValue
        config = SysConfig()
        config.configKey = configKey
        retConfig = self.configMapper.selectConfig(config)
        if string_utils.isNotNull(retConfig):
            self.redisCache.setCacheObject(self.getCacheKey(configKey), retConfig.configValue)
            return retConfig.configValue
        return ""

    def selectCaptchaEnabled(self) -> bool:
        captchaEnabled = self.selectConfigByKey("sys.account.captchaEnabled")
        if string_utils.isEmpty(captchaEnabled):
            return True
        return convert.to_bool(captchaEnabled)

    def selectConfigList(self, config: SysConfig) -> list:
        return self.configMapper.selectConfigList(config)

    def insertConfig(self, config: SysConfig) -> int:
        row = self.configMapper.insertConfig(config)
        if row > 0:
            self.redisCache.setCacheObject(self.getCacheKey(config.configKey), config.configValue)
        return row

    def updateConfig(self, config: SysConfig) -> int:
        temp = self.configMapper.selectConfigById(config.configId)
        if not string_utils.equals(temp.configKey, config.configKey):
            self.redisCache.deleteObject(self.getCacheKey(temp.configKey))
        row = self.configMapper.updateConfig(config)
        if row > 0:
            self.redisCache.setCacheObject(self.getCacheKey(config.configKey), config.configValue)
        return row

    def deleteConfigByIds(self, configIds: list) -> None:
        for configId in configIds:
            config = self.selectConfigById(configId)
            if string_utils.equals(YES, config.configType):
                raise ServiceException("内置参数【{}】不能删除 ".format(java_str(config.configKey)))
            self.configMapper.deleteConfigById(configId)
            self.redisCache.deleteObject(self.getCacheKey(config.configKey))

    def loadingConfigCache(self) -> None:
        for config in self.configMapper.selectConfigList(SysConfig()):
            self.redisCache.setCacheObject(self.getCacheKey(config.configKey), config.configValue)

    def clearConfigCache(self) -> None:
        keys = self.redisCache.keys(SYS_CONFIG_KEY + "*")
        self.redisCache.deleteObject(keys)

    def resetConfigCache(self) -> None:
        self.clearConfigCache()
        self.loadingConfigCache()

    def checkConfigKeyUnique(self, config: SysConfig) -> bool:
        configId = -1 if string_utils.isNull(config.configId) else config.configId
        info = self.configMapper.checkConfigKeyUnique(config.configKey)
        if string_utils.isNotNull(info) and info.configId != configId:
            return NOT_UNIQUE
        return UNIQUE

    def getCacheKey(self, configKey: str | None) -> str:
        return SYS_CONFIG_KEY + java_str(configKey)
