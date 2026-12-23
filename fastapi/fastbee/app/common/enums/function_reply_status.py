"""com.fastbee.common.enums.FunctionReplyStatus (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/FunctionReplyStatus.java):
how a service invocation answered, by code and word."""

from __future__ import annotations

from fastbee.web.jackson import JavaEnum

# (code, message) of each constant, in declaration order
_MEMBERS = {
    "SUCCESS": (200, "设备执行成功"),
    "FAIl": (201, "指令执行失败"),
    "UNKNOWN": (204, "设备超时未回复"),
    "NORELY": (203, "指令下发成功"),
}


class FunctionReplyStatus(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.FunctionReplyStatus"
    __constants__ = ("SUCCESS", "FAIl", "UNKNOWN", "NORELY")

    SUCCESS = "SUCCESS"
    FAIl = "FAIl"
    UNKNOWN = "UNKNOWN"
    NORELY = "NORELY"

    @property
    def code(self) -> int:
        return _MEMBERS[str(self)][0]

    @property
    def message(self) -> str:
        return _MEMBERS[str(self)][1]


FunctionReplyStatus.SUCCESS = FunctionReplyStatus("SUCCESS")
FunctionReplyStatus.FAIl = FunctionReplyStatus("FAIl")
FunctionReplyStatus.UNKNOWN = FunctionReplyStatus("UNKNOWN")
FunctionReplyStatus.NORELY = FunctionReplyStatus("NORELY")
