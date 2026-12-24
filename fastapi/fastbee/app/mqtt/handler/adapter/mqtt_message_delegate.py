"""com.fastbee.mqtt.handler.adapter.MqttMessageHandler and MqttMessageDelegate (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/adapter/):
消息代理类,根据注解{@link com.fastbee.mqtt.annotation.Process} 分发处理类.  The @Process
annotation becomes the ``PROCESS_TYPE`` attribute each handler class declares; the delegate
collects the handler beans and dispatches by packet type."""

from __future__ import annotations

import logging
from typing import Any

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType

log = logging.getLogger("fastbee.MqttMessageDelegate")


class MqttHandler:
    """The interface MqttHandler: handler(ctx, message)."""

    PROCESS_TYPE: Any = None  # the @Process(MqttMessageType.X) of the class

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        raise NotImplementedError


class MqttMessageDelegate:
    # /**mqtt报文类型为key，报文处理类为值*/
    def __init__(self, handlers: list[MqttHandler]) -> None:
        if not handlers:  # CollectionUtils.isEmpty(handlers)
            from fastbee.web.errors import ServiceException

            raise ServiceException("报文处理类为空")
        # /*将处理类缓存到map*/
        self.processor: dict[MqttMessageType, MqttHandler] = {}
        for handler in handlers:
            annotation = getattr(type(handler), "PROCESS_TYPE", None)
            if annotation is not None:
                self.processor[annotation] = handler

    # /** 匹配报文处理类 */
    def process(self, ctx, message) -> None:  # noqa: A002
        # /*获取固定头的报文类型*/
        messageType = message.fixedHeader().messageType

        # /*处理客户端连接时，先判断Attribute是否存储Session*/
        if MqttMessageType.CONNECT != messageType and AttributeUtils.getSession(ctx.channel()) is None:
            log.error("=>客户端未连接")
            from fastbee.web.errors import ServiceException

            raise ServiceException("客户端未连接")
        handler = self.processor.get(messageType)
        # Optional.of(processor.get(messageType)).ifPresent(...): a type without a handler is a NPE
        if handler is None:
            from fastbee.web.errors import NullPointerException

            raise NullPointerException(None)
        handler.handler(ctx, message)
