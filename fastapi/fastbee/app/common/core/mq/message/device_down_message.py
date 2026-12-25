"""com.fastbee.common.core.mq.message.DeviceDownMessage (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/message/DeviceDownMessage.java):
设备下发指令model, the builder form the publish paths fill."""

from __future__ import annotations

from typing import Any, Optional


class DeviceDownMessage:
    """The @Builder fields and their defaults; build(**fields) reads like DeviceDownMessage.builder()...build()."""

    def __init__(
        self,
        messageId: str | None = None,  # noqa: N803
        timestamp: int | None = None,
        body: Any = None,
        identifier: str | None = None,
        productId: int | None = None,  # noqa: N803
        serialNumber: str | None = None,  # noqa: N803
        subSerialNumber: str | None = None,  # noqa: N803
        subFlag: bool = False,  # noqa: N803
        slaveId: int | None = None,  # noqa: N803
        code=None,
        count: int = 0,
        address: int = 0,
        protocolCode: str | None = None,  # noqa: N803
        values: Optional[list] = None,  # noqa: N803
        topic: str | None = None,
        subCode: str | None = None,  # noqa: N803
        serverType=None,  # noqa: N803
    ) -> None:
        self.messageId = messageId  # noqa: N815
        # /** 时间戳，单位毫秒 */
        self.timestamp = timestamp
        # /** 消息体 */
        self.body = body
        # /*下发的指令,服务调用的时候就是服务标识符*/
        self.identifier = identifier
        # /*产品id*/
        self.productId = productId  # noqa: N815
        # /** 设备编码 */
        self.serialNumber = serialNumber  # noqa: N815
        # /*网关设备编码*/
        self.subSerialNumber = subSerialNumber  # noqa: N815
        # /** true: 表示是一条发往网关子设备的指令 默认是false */
        self.subFlag = subFlag  # noqa: N815
        # /** 从机编号 */
        self.slaveId = slaveId  # noqa: N815
        self.code = code
        self.count = count
        self.address = address
        self.protocolCode = protocolCode  # noqa: N815
        self.values = values
        self.topic = topic
        self.subCode = subCode  # noqa: N815
        self.serverType = serverType  # noqa: N815


def build(**fields) -> DeviceDownMessage:
    """DeviceDownMessage.builder()...build(): the builder calls of the publish paths."""
    return DeviceDownMessage(**fields)
