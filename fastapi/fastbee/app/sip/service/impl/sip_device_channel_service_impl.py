"""com.fastbee.sip.service.impl.SipDeviceChannelServiceImpl (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/service/impl/SipDeviceChannelServiceImpl.java):
监控设备通道信息Service业务层处理, with the GB28181 channel tree."""

from __future__ import annotations

import logging
from functools import cmp_to_key

from fastbee.app.common.core.redis.redis_key_builder import RedisKeyBuilder
from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.sip.domain.sip_device_channel import SipDeviceChannel
from fastbee.app.sip.enums.device_channel_status import DeviceChannelStatus
from fastbee.app.sip.model.base_tree import BaseTree
from fastbee.app.sip.util.sip_util import BUSINESS_GROUP, VIRTUAL_ORGANIZATION
from fastbee.web import container
from fastbee.web.text import java_str

log = logging.getLogger("com.fastbee.sip.service.impl.SipDeviceChannelServiceImpl")


class SipDeviceChannelServiceImpl:
    def __init__(self) -> None:
        self.sipDeviceChannelMapper = container.bean("com.fastbee.sip.mapper.SipDeviceChannelMapper")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.productService = container.bean("com.fastbee.iot.service.IProductService")
        self.sipDeviceMapper = container.bean("com.fastbee.sip.mapper.SipDeviceMapper")
        self.streamSession = container.bean("com.fastbee.sip.server.VideoSessionManager")

    def updateChannel(self, deviceId: str, channel: SipDeviceChannel) -> None:  # noqa: N803
        deviceChannel = self.sipDeviceChannelMapper.selectSipDeviceChannelByChannelSipId(channel.channelSipId)
        if deviceChannel is None:
            self.insertSipDeviceChannel(channel)
        else:
            channel.id = deviceChannel.id
            self.sipDeviceChannelMapper.updateSipDeviceChannel(channel)

    def selectSipDeviceChannelByChannelId(self, channelId: int | None) -> SipDeviceChannel | None:  # noqa: N802
        return self.sipDeviceChannelMapper.selectSipDeviceChannelById(channelId)

    def selectSipDeviceChannelByChannelSipId(self, channelSipId: str) -> SipDeviceChannel | None:  # noqa: N802
        return self.sipDeviceChannelMapper.selectSipDeviceChannelByChannelSipId(channelSipId)

    def selectSipDeviceChannelByDeviceSipId(self, deviceSipId: str) -> list:  # noqa: N802
        return self.sipDeviceChannelMapper.selectSipDeviceChannelByDeviceSipId(deviceSipId)

    def selectSipDeviceChannelList(self, sipDeviceChannel: SipDeviceChannel) -> list:  # noqa: N802
        user = security_utils.getLoginUser().user
        sipDeviceChannel.tenantId = user.userId
        lst = self.sipDeviceChannelMapper.selectSipDeviceChannelList(sipDeviceChannel)
        newList = []
        if lst is not None and len(lst) > 0:
            for channel in lst:
                newList.append(self.updateChannelStatus(channel))
        return newList

    def updateChannelStatus(self, channel: SipDeviceChannel) -> SipDeviceChannel:  # noqa: N802
        streamid = "gb_play_%s_%s" % (java_str(channel.deviceSipId), java_str(channel.channelSipId))
        sinfo = self.streamSession.getSessionInfo(channel.deviceSipId, channel.channelSipId, streamid, "play")
        if sinfo is not None:
            channel.streamPush = 1 if sinfo.pushing else 0
            channel.streamRecord = 1 if sinfo.recording else 0
            channel.videoRecord = 1 if sinfo.videoRecord else 0
        return channel

    def insertSipDeviceChannelGen(self, createNum: int | None, sipDeviceChannel: SipDeviceChannel) -> str:  # noqa: N802
        ret = 0
        devuserid = 0
        channeluserid = 0
        tmpdev = sipDeviceChannel.deviceSipId
        tmpchannel = sipDeviceChannel.channelSipId
        cacheObj = self.redisCache.getCacheObject(RedisKeyBuilder.buildSipDeviceidCacheKey(java_str(tmpdev)))
        if cacheObj is not None:
            devuserid = int(cacheObj)
        cacheObj = self.redisCache.getCacheObject(
            RedisKeyBuilder.buildSipDeviceidCacheKey(java_str(tmpchannel))
        )
        if cacheObj is not None:
            channeluserid = int(cacheObj)
        devstr = "%06d" % (devuserid + 1)
        sipDeviceChannel.deviceSipId = java_str(tmpdev) + devstr
        sipDeviceChannel.status = DeviceChannelStatus.notused.getValue()
        # 限制最大添加数量为10
        if createNum > 10:
            createNum = 10
        for i in range(1, createNum + 1):
            channelstr = "%06d" % (channeluserid + i)
            sipDeviceChannel.channelSipId = java_str(tmpchannel) + channelstr
            deviceChannel = self.sipDeviceChannelMapper.selectSipDeviceChannelByChannelSipId(
                sipDeviceChannel.channelSipId
            )
            if deviceChannel is None:
                ret = self.insertSipDeviceChannel(sipDeviceChannel)
        self.redisCache.incr(RedisKeyBuilder.buildSipDeviceidCacheKey(java_str(tmpdev)), 1)
        self.redisCache.incr(RedisKeyBuilder.buildSipDeviceidCacheKey(java_str(tmpchannel)), createNum)
        if ret > 0:
            return java_str(tmpdev) + devstr
        return ""

    def insertSipDeviceChannel(self, sipDeviceChannel: SipDeviceChannel) -> int:  # noqa: N802
        product = self.productService.getProductBySerialNumber(sipDeviceChannel.deviceSipId)
        if product is not None:
            sipDeviceChannel.tenantId = product.tenantId
            sipDeviceChannel.tenantName = product.tenantName
            sipDeviceChannel.productId = product.productId
            sipDeviceChannel.productName = product.productName
        sipDeviceChannel.createTime = date_utils.getNowDate()
        return self.sipDeviceChannelMapper.insertSipDeviceChannel(sipDeviceChannel)

    def updateSipDeviceChannel(self, sipDeviceChannel: SipDeviceChannel) -> int:  # noqa: N802
        return self.sipDeviceChannelMapper.updateSipDeviceChannel(sipDeviceChannel)

    def updateSipDeviceChannelStatus(self, ChannelId: str, status: int | None) -> int:  # noqa: N802, N803
        sipDeviceChannel = self.sipDeviceChannelMapper.selectSipDeviceChannelByChannelSipId(ChannelId)
        if sipDeviceChannel is not None:
            if sipDeviceChannel.registerTime is None and status == 2:
                sipDeviceChannel.registerTime = date_utils.getNowDate()
            sipDeviceChannel.status = status
            return self.sipDeviceChannelMapper.updateSipDeviceChannel(sipDeviceChannel)
        return 0

    def deleteSipDeviceChannelByChannelIds(self, channelIds: list) -> int:  # noqa: N802
        return self.sipDeviceChannelMapper.deleteSipDeviceChannelByIds(channelIds)

    def deleteSipDeviceChannelByChannelId(self, channelId: int) -> int:  # noqa: N802
        return self.sipDeviceChannelMapper.deleteSipDeviceChannelById(channelId)

    def queryVideoDeviceTree(  # noqa: N802
        self, deviceId: str, parentId: str | None, onlyCatalog: bool
    ) -> list[BaseTree] | None:
        device = self.sipDeviceMapper.selectSipDeviceBySipId(deviceId)
        if device is None:
            return None
        if parentId is None or parentId == deviceId:
            # 字根节点开始查询
            rootNodes = self._get_root_nodes(deviceId, True, not onlyCatalog)
            return _transport_channels_to_tree(rootNodes, "")

        if len(parentId) % 2 != 0:
            return None
        if len(parentId) == 10:
            if onlyCatalog:
                return None
            # parentId为行业编码， 其下不会再有行政区划
            channels = self.sipDeviceChannelMapper.selectChannelByCivilCode(deviceId, parentId)
            return _transport_channels_to_tree(channels, parentId)
        # 查询其下的行政区划和摄像机
        channelsForCivilCode = self.sipDeviceChannelMapper.selectChannelWithCivilCodeAndLength(
            deviceId, parentId, len(parentId) + 2
        )
        if not onlyCatalog:
            channels = self.sipDeviceChannelMapper.selectChannelByCivilCode(deviceId, parentId)

            for channel in channels:
                flag = False
                for deviceChannel in channelsForCivilCode:
                    if channel.channelSipId == deviceChannel.channelSipId:
                        flag = True
                if not flag:
                    channelsForCivilCode.append(channel)
        return _transport_channels_to_tree(channelsForCivilCode, parentId)

    def _get_root_nodes(  # noqa: N802
        self, deviceId: str, haveCatalog: bool, haveChannel: bool
    ) -> list[SipDeviceChannel] | None:
        if not haveCatalog and not haveChannel:
            return None
        result = []
        # 使用行政区划
        length = self.sipDeviceChannelMapper.getChannelMinLength(deviceId)
        if length is None:
            return None
        if length <= 10:
            if haveCatalog:
                provinceNode = self.sipDeviceChannelMapper.selectChannelWithCivilCodeAndLength(
                    deviceId, None, length
                )
                if provinceNode is not None and len(provinceNode) > 0:
                    result += provinceNode
            if haveChannel:
                # 查询那些civilCode不在通道中的不规范通道，放置在根目录
                nonstandardNode = self.sipDeviceChannelMapper.selectChannelWithoutCiviCode(deviceId)
                if nonstandardNode is not None and len(nonstandardNode) > 0:
                    result += nonstandardNode
        else:
            if haveChannel:
                deviceChannels = self.sipDeviceChannelMapper.selectSipDeviceChannelByDeviceSipId(deviceId)
                if deviceChannels is not None and len(deviceChannels) > 0:
                    result += deviceChannels
        return result


def _transport_channels_to_tree(  # noqa: N802
    channels: list[SipDeviceChannel] | None, parentId: str
) -> list[BaseTree] | None:
    if channels is None:
        return None
    treeNotes = []
    if len(channels) == 0:
        return treeNotes
    for channel in channels:
        node = BaseTree()
        node.id = channel.channelSipId
        node.deviceId = channel.deviceSipId
        node.name = channel.channelName
        node.pid = parentId
        node.basicData = channel
        node.parent = False
        if len(channel.channelSipId) > 8:
            if len(channel.channelSipId) > 13:
                gbCodeType = channel.channelSipId[10:13]
                node.parent = gbCodeType == BUSINESS_GROUP or gbCodeType == VIRTUAL_ORGANIZATION
        else:
            node.parent = True
        treeNotes.append(node)
    treeNotes.sort(key=cmp_to_key(_base_tree_compare_to))
    return treeNotes


def _base_tree_compare_to(this: BaseTree, treeNode: BaseTree) -> int:
    """BaseTree.compareTo: the parents after the children, and within a group the names in the
    order Collator.getInstance(Locale.CHINA) gives, reversed.  The collation used here is the
    CLDR root one approximated: latin letters before the CJK ideographs, the ideographs by
    code point (pinyin collation keeps them apart only in a full table the port does not have)."""
    if this.parent or treeNode.parent:
        if not this.parent and not treeNode.parent:
            return _collator_compare(treeNode.name, this.name)
        if this.parent:
            return 1
        return -1
    return _collator_compare(treeNode.name, this.name)


def _collator_compare(left: str | None, right: str | None) -> int:
    """java.text.Collator.compare for Locale.CHINA, on the strengths the tree sort can see."""
    a, b = java_str(left), java_str(right)
    if a == b:
        return 0
    ka, kb = _collation_key(a), _collation_key(b)
    return -1 if ka < kb else (1 if ka > kb else 0)


def _collation_key(text: str) -> list[tuple[int, int, int]]:
    """One tuple per character: primary (the script class, then its order in it), then the
    tertiary case weight, as the CLDR root ordering lays them out."""
    key = []
    for char in text:
        code = ord(char)
        primary, order = _primary_weight(char, code)
        case = 0 if char.isupper() or code > 0x2000 else 1  # lowercases before uppers, as tertiary
        key.append((primary, order, case))
    return key


def _primary_weight(char: str, code: int) -> tuple[int, int]:
    """The CLDR root primary order: ignorable punctuation, digits, latin, other scripts, the CJK
    ideographs (their pinyin collation in Java; the code point order approximates it here)."""
    if code in (0x20,):  # space sorts before everything that carries weight
        return (0, code)
    if char.isdigit():
        return (1, code)
    if "a" <= char <= "z":
        return (2, code)
    if "A" <= char <= "Z":
        return (2, code)  # the uppercases differ only in their tertiary weight
    if code < 0x2E80:  # the rest of the latin, greek, cyrillic... scripts before the ideographs
        return (3, code)
    return (4, code)  # CJK: pinyin in Java, the code point order here
