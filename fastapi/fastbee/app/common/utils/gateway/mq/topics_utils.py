"""com.fastbee.common.utils.gateway.mq.TopicsUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/gateway/mq/TopicsUtils.java):
the topic builder the publish paths read and the topic matcher the broker routes with."""

from __future__ import annotations

import logging

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.web.text import java_split, java_str

log = logging.getLogger("fastbee")


class TopicsUtils:
    enabled = True  # @Value on the configuration: the default the bean field holds

    def buildTopic(self, productId: int | None, serialNumber: str | None, type) -> str:  # noqa: A002, N802
        """订阅属性: 如果启动emq 则为 /+/+/property/post, 如果启动netty的mqttBroker 则为
        /{productId}/{serialNumber}/property/post.  发布都为：/{productId}/{serialNumber}/property/get"""
        product = java_str(productId)
        if productId is None or productId == -1 or productId == 0:
            product = "+"
        if serialNumber is None or serialNumber == "":
            serialNumber = "+"
        if type.type == 0:
            return (
                "/" + product + "/" + serialNumber + type.topicSuffix
                if self.enabled
                else FastBeeConstant.MQTT.PREDIX + type.topicSuffix
            )
        return "/" + product + "/" + serialNumber + type.topicSuffix

    # /** 获取所有可订阅的主题 */
    def getAllPost(self):  # noqa: N802
        from fastbee.app.common.enums.topic_type import TopicType
        from fastbee.app.common.utils.gateway.mq.topics_post import TopicsPost

        qos = []
        topics = []
        post = TopicsPost()
        for name in TopicType.__constants__:
            topicType = getattr(TopicType, name)
            if topicType.type == 0:
                topic = self.buildTopic(0, None, topicType)
                topics.append(topic)
                qos.append(1)
        post.topics = topics
        post.qos = qos
        return post

    # /** 从topic中获取IMEI号 IMEI即是设备编号 */
    def parseProductId(self, topic: str) -> int:  # noqa: N802
        values = java_split(topic, "/")
        return int(values[1])

    # /** 从topic中获取IMEI号 IMEI即是设备编号 */
    def parseSerialNumber(self, topic: str) -> str:  # noqa: N802
        values = java_split(topic, "/")
        # 从topic分段中按长度识别设备编号，设备编号通常长度>9
        for s in values:  # noqa: A002
            if len(s) > 9:
                return s
        return values[2] if len(values) > 2 else values[0]

    # /** 获取topic 判断字段 name */
    def parseTopicName(self, topic: str) -> str:  # noqa: N802
        return java_split(topic, "/")[3]

    # /** 获取topic 判断字段 name */
    def parseTopicName4(self, topic: str) -> str:  # noqa: N802
        return java_split(topic, "/")[4]

    # /** 从topic解析物模型类型 */
    def getThingsModel(self, topic: str) -> str:  # noqa: N802
        split = java_split(topic, "/")
        return split[2].upper()

    # /** 检查topic的合法性 */
    @staticmethod
    def validTopicFilter(topicNameList: list[str]) -> bool:  # noqa: N802
        from fastbee.app.common.utils.string_utils import isEmpty

        for topicName in topicNameList:
            if isEmpty(topicName):
                return False
            # 以#或+符号开头的、以/符号结尾的及不存在/符号的订阅按非法订阅处理
            if (
                topicName.lower().startswith("#")
                or topicName.lower().startswith("+")
                or topicName.lower().endswith("/")
                or "/" not in topicName
            ):
                return False
            if "#" in topicName:
                # 不是以/#字符串结尾的订阅按非法订阅处理
                if not topicName.lower().endswith("/#"):
                    return False
                # 如果出现多个#符号的订阅按非法订阅处理
                if countOccurrencesOf(topicName, "#") > 1:  # noqa: N806
                    return False
            if "+" in topicName:
                # 如果+符号和/+字符串出现的次数不等的情况按非法订阅处理
                if countOccurrencesOf(topicName, "+") != countOccurrencesOf(topicName, "/+"):  # noqa: N806
                    return False
        return True

    # /** 判断topic与topicFilter是否匹配，topic与topicFilter需要符合协议规范 */
    @staticmethod
    def matchTopic(topic: str, topicFilter: str) -> bool:  # noqa: N802
        if "+" in topic or "#" in topic:
            topicSpilts = java_split(topic, "/")  # noqa: N806
            filterSpilts = java_split(topicFilter, "/")  # noqa: N806

            if "#" not in topic and len(topicSpilts) < len(filterSpilts):
                return False

            for i in range(len(topicSpilts)):
                if i >= len(filterSpilts):
                    return False  # filterSpilts[i]: past the filter is an IndexOutOfBounds,
                    # which the netty callers see as a failed match, not a close
                level = topicSpilts[i]
                if level != filterSpilts[i] and level != "+" and level != "#":
                    return False
        else:
            return topic == topicFilter
        return True

    # /** 根据指定topic搜索所有订阅的topic */
    @staticmethod
    def searchTopic(topic: str) -> list[str] | None:  # noqa: N802
        try:
            topicList = [topic]
            # 先处理#通配符
            filterDup = java_split(topic, "/")  # noqa: N806
            source = list(range(len(filterDup)))
            itemTopic = ""
            for i in range(len(filterDup)):
                item = itemTopic + "#"
                topicList.append(item)
                itemTopic = itemTopic + filterDup[i] + "/"
                continue
            # 处理+通配符
            map = handle(source)  # noqa: A002
            for key in map:
                arr = _copy(filterDup)
                for index in key:
                    arr[index] = "+"
                newTopic = _concat(arr, "/")
                topicList.append(newTopic)
            return topicList
        except Exception as e:  # noqa: BLE001
            log.error("=>查询topic异常", exc_info=e)
            return None


def handle(src: list[int]) -> dict[tuple[int, ...], bool]:
    """TopicsUtils.handle(int[]): every subset of the segment indexes, as Java's 32-bit
    bitmask loop builds it, in the iteration order of Java's HashMap<List<Integer>, Boolean>.
    Java's ``(i << (31 - j)) >> 31 == -1`` reads the sign bit of the wrapped int, which is bit
    j of i — the mask below asks exactly that.  A topic of 32 segments or more overflows
    Java's loop bound differently; no real topic goes there."""
    nCnt = len(src)  # noqa: N806
    nBit = 0xFFFFFFFF >> (32 - nCnt) if nCnt < 32 else 0  # noqa: N806
    subsets: list[tuple[int, ...]] = []
    for i in range(1, nBit + 1):
        list_ = []
        for j in range(nCnt):
            if (i << (31 - j)) & 0x80000000:
                list_.append(j)
        subsets.append(tuple(list_))
    # Map<List<Integer>, Boolean> iteration order: bucket of the spread list hash, ties by
    # insertion order (java_hash_order of the ported jackson)
    cap = 16
    while len(subsets) > cap * 3 // 4:
        cap <<= 1
    position = {item: index for index, item in enumerate(subsets)}
    ordered = sorted(subsets, key=lambda item: ((_spread(_list_hash(item))) & (cap - 1), position[item]))
    map: dict[tuple[int, ...], bool] = {}  # noqa: A002
    for item in ordered:
        map[item] = True
    return map


def _list_hash(items: tuple[int, ...]) -> int:
    """java.util.List.hashCode of Integer elements: h = 31*h + element, starting at 1."""
    h = 1
    for item in items:
        h = (31 * h + item) & 0xFFFFFFFF
    return h


def _spread(h: int) -> int:
    """HashMap.hash(key): h ^ (h >>> 16)."""
    return h ^ (h >> 16)


def countOccurrencesOf(text: str, needle: str) -> int:  # noqa: N802
    """org.springframework.util.StringUtils.countOccurrencesOf."""
    return text.count(needle)


def _copy(source: list[str]) -> list[str]:
    """com.fastbee.common.utils.collection.CollectionUtils.copy(String[]): a copy, null where
    the source is empty."""
    if not source:
        return None  # type: ignore[return-value]
    return list(source)


def _concat(source: list[str], split: str) -> str:
    """CollectionUtils.concat(String[], String)."""
    if not source:
        return None  # type: ignore[return-value]
    result = ""
    for i, item in enumerate(source):
        result = result + item
        if i != len(source) - 1:
            result = result + split
    return result
