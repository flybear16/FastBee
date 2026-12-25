"""com.fastbee.common.core.mq.message.InstructionsMessage (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/message/InstructionsMessage.java):
指令下发组将的model."""

from __future__ import annotations


class InstructionsMessage:
    def __init__(self) -> None:
        # /*下发的数据*/
        self.message: bytes | None = None
        # /*MQTt-下发的topic*/
        self.topicName: str | None = None  # noqa: N815
        # /*设备编号*/
        self.serialNumber: str | None = None  # noqa: N815
