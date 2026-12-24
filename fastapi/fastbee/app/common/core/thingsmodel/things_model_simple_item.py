"""com.fastbee.common.core.thingsModel.ThingsModelSimpleItem (springboot/fastbee-common/src/main/java/com/fastbee/common/core/thingsModel/ThingsModelSimpleItem.java)."""

from __future__ import annotations

from typing import Any


class ThingsModelSimpleItem:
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
        from fastbee.app.common.utils import date_utils

        self.ts = self.ts if self.ts is not None else date_utils.getNowDate()
        return self.ts

    def setTs(self, ts) -> None:  # noqa: N802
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
