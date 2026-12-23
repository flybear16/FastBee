"""com.fastbee.common.core.redis.RedisKeyBuilder (springboot/fastbee-common/src/main/java/com/fastbee/common/core/redis/RedisKeyBuilder.java):
the Redis key of every cache the backend keeps."""

from __future__ import annotations

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant

REDIS = FastBeeConstant.REDIS


class RedisKeyBuilder:
    @staticmethod
    def buildDeviceOnlineListKey() -> str:  # 设备在线列表缓存key
        return REDIS.DEVICE_ONLINE_LIST

    @staticmethod
    def buildDeviceRtCacheKey(serialNumber: str) -> str:  # 设备实时数据key
        return REDIS.DEVICE_RUNTIME_DATA + serialNumber

    @staticmethod
    def buildDeviceRtParamsKey(serialNumber: str) -> str:  # 设备通讯协议参数
        return REDIS.DEVICE_PROTOCOL_PARAM + serialNumber

    @staticmethod
    def buildFirmwareCachedKey(firmwareId: int) -> str:  # 固件版本缓存key
        return REDIS.FIRMWARE_VERSION + str(firmwareId)

    @staticmethod
    def buildPropReadCacheKey(serialNumber: str) -> str:  # 属性读取回调缓存key
        return REDIS.PROP_READ_STORE + serialNumber

    @staticmethod
    def buildTSLVCacheKey(productId: int, serialNumber: str) -> str:
        """物模型值命名缓存key: TSLV:{productId}_{deviceNumber}, the device number in upper case."""
        return REDIS.DEVICE_PRE_KEY + str(productId) + "_" + serialNumber.upper()

    @staticmethod
    def buildTSLCacheKey(productId: int) -> str:
        """物模型缓存key: Key:TSL:{productId}, hkey: identity, value: thingsModel."""
        return REDIS.TSL_PRE_KEY + str(productId)

    @staticmethod
    def buildSipRecordinfoCacheKey(recordKey: str) -> str:  # 录像缓存key
        return REDIS.RECORDINFO_KEY + recordKey

    @staticmethod
    def buildSipDeviceidCacheKey(id: str) -> str:  # 设备id缓存key
        return REDIS.DEVICEID_KEY + id

    @staticmethod
    def buildStreamCacheKey(*args) -> str:
        """ipCSEQ缓存key, by a stream id alone or by device id, channel id, stream and ssrc."""
        if len(args) == 1:
            return REDIS.STREAM_KEY + args[0]
        deviceId, channelId, stream, ssrc = args
        return REDIS.STREAM_KEY + deviceId + ":" + channelId + ":" + stream + ":" + ssrc

    @staticmethod
    def buildInviteCacheKey(type: str, deviceId: str, channelId: str, stream: str, ssrc: str) -> str:  # noqa: A002
        return REDIS.INVITE_KEY + type + ":" + deviceId + ":" + channelId + ":" + stream + ":" + ssrc

    @staticmethod
    def buildSipCSEQCacheKey(CSEQ: str) -> str:  # ipCSEQ缓存key  # noqa: N803
        return REDIS.SIP_CSEQ_PREFIX + CSEQ

    @staticmethod
    def buildModbusCacheKey(productId: int) -> str:  # modbus指令缓存key
        return REDIS.POLL_MODBUS_KEY + str(productId)

    @staticmethod
    def buildDownMessageIdCacheKey(serialNumber: str) -> str:  # 缓存设备下发指令消息ID
        return REDIS.DEVICE_MESSAGE_ID

    @staticmethod
    def buildDeviceMsgCacheKey(serialNumber: str) -> str:  # 缓存产品id，设备编号，协议编号
        return REDIS.DEVICE_MSG + serialNumber
