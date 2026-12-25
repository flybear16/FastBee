"""com.fastbee.common.core.thingsModel.ThingsModelSimpleItem (springboot/fastbee-common/src/main/java/com/fastbee/common/core/thingsModel/ThingsModelSimpleItem.java)."""

from __future__ import annotations

from typing import Any

from fastbee.web.jackson import Field, JavaBean


class ThingsModelSimpleItem(JavaBean):
    __java_name__ = "com.fastbee.common.core.thingsModel.ThingsModelSimpleItem"

    __fields__ = (
        # /** 物模型唯一标识符 */
        Field('id', 'String', None, 'id'),
        # /** 物模型值 */
        Field('value', 'String', None, 'value'),
        # /** 更新时间 */
        Field('ts', 'Date', None, 'ts', 'yyyy-MM-dd HH:mm:ss'),
        Field('slaveId', 'Integer', None, 'slaveId'),
        # /** 备注 **/
        Field('remark', 'String', None, 'remark'),
        Field('timestamp', 'String', None, 'timestamp'),
        # isBit(): the getter names the JSON property 'bit', as fastjson2 and Jackson read it
        Field('isBit', 'boolean', False, 'bit'),
    )

    def __init__(self, *arguments: Any) -> None:
        """The one constructor Java's @AllArgsConstructor writes, and the (id, value, remark)
        and (id, value, slaveId, remark) overloads; a no-arg call takes the defaults."""
        self.id: str | None = None
        self.value: str | None = None
        self.ts: Any = None  # @JsonFormat(shape = STRING, pattern = "yyyy-MM-dd HH:mm:ss", GMT+8)
        self.slaveId: int | None = None
        self.remark: str | None = None
        self.timestamp: str | None = None
        self.isBit: bool = False  # noqa: N806
        if len(arguments) == 3:  # ThingsModelSimpleItem(String id, String value, String remark)
            self.id, self.value, self.remark = arguments
        elif len(arguments) == 4:  # ThingsModelSimpleItem(String id, String value, Integer slaveId, String remark)
            self.id, self.value, self.slaveId, self.remark = arguments
        elif arguments:
            raise TypeError("no Java constructor takes %d arguments" % len(arguments))

    def getTs(self):  # noqa: N802
        return self.ts

    def setTs(self, ts) -> None:  # noqa: N802
        # the Java setter fills a null with the moment of the call; the getter only returns the
        # field, so an item nobody stamped serializes without its ts
        if ts is None:
            from fastbee.app.common.utils import date_utils

            ts = date_utils.getNowDate()
        self.ts = ts

    def isBit(self) -> bool:  # noqa: N802
        return self.isBit

    def setBit(self, bit: bool) -> None:  # noqa: N802
        self.isBit = bit

    def getSlaveId(self) -> int | None:  # noqa: N802
        return self.slaveId

    def setSlaveId(self, slaveId: int | None) -> None:  # noqa: N802
        self.slaveId = slaveId

    def getRemark(self) -> str | None:  # noqa: N802
        return self.remark

    def setRemark(self, remark: str | None) -> None:  # noqa: N802
        self.remark = remark

    def getValue(self) -> str | None:  # noqa: N802
        return self.value

    def setValue(self, value: str | None) -> None:  # noqa: N802
        self.value = value

    def getId(self) -> str | None:  # noqa: N802
        return self.id

    def setId(self, id: str | None) -> None:  # noqa: N802, A002
        self.id = id

    def getTimestamp(self) -> str | None:  # noqa: N802
        return self.timestamp

    def setTimestamp(self, timestamp: str | None) -> None:  # noqa: N802
        self.timestamp = timestamp


def fastjson_items_text(items) -> str:
    """JSON.toJSONString(List<ThingsModelSimpleItem>): fastjson2 reads the getters of the class,
    sorts them alphabetically and leaves the null properties out — bit (of isBit()), id, remark,
    slaveId, timestamp, ts, value; the ts pattern of the @JsonFormat cuts the milliseconds
    (measured against the running oracle: the shadow branch's push is
    [{"bit":false,"id":"switch","value":"false"}], a decode stamps its items and writes
    "ts":"2026-12-25 13:30:05")."""
    import fastbee.fastjson as fastjson

    return fastjson.dumps(items, class_names=False)
