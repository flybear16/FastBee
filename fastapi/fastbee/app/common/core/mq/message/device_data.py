"""com.fastbee.common.core.mq.message.DeviceData (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/message/DeviceData.java):
消息解析model, what the protocol's decode and encode read (a Message subclass)."""

from __future__ import annotations

from typing import Any, Optional

from fastbee.app.common.core.mq.message.device_down_message import DeviceDownMessage


class DeviceData:
    """The builder form of the Java class over the Message base's own fields."""

    def __init__(
        self,
        clientId: str | None = None,  # noqa: N803
        messageId: str | None = None,  # noqa: N803
        serNo: str | None = None,  # noqa: N803
        channelId: str | None = None,  # noqa: N803
        topicName: str | None = None,  # noqa: N803
        serialNumber: str | None = None,  # noqa: N803
        data: Optional[bytes] = None,  # noqa: N803
        buf: Any = None,
        messageType: int = 0,  # noqa: N803
        downMessage: DeviceDownMessage | None = None,  # noqa: N803
        body: Any = None,
        type: int = 0,  # noqa: N803, A002
        code=None,
        prop: Any = None,
        isEnabledTest: bool = False,  # noqa: N803
        productId: int | None = None,  # noqa: N803
    ) -> None:
        self.clientId = clientId  # noqa: N815
        self.messageId = messageId  # noqa: N815
        self.serNo = serNo  # noqa: N815
        self.channelId = channelId  # noqa: N815
        # /*topic*/
        self.topicName = topicName  # noqa: N815
        # /*设备编号*/
        self.serialNumber = serialNumber  # noqa: N815
        # /*原数据*/
        self.data = data
        self.buf = buf
        # /*消息类型 1.设备上报数据 2.设备回调数据*/
        self.messageType = messageType  # noqa: N815
        # /*下发数据model*/
        self.downMessage = downMessage  # noqa: N815
        self.body = body
        # /*MQTT OR 其他*/
        self.type = type
        # /*Modbus*/
        self.code = code
        self.prop = prop
        # /*是否使用modbus客户端模拟测试*/
        self.isEnabledTest = isEnabledTest  # noqa: N815
        # /**产品id*/
        self.productId = productId  # noqa: N815
