"""com.fastbee.mqtt.handler.adapter.MqttMessageAdapter (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/adapter/MqttMessageAdapter.java):
the pipeline tail — a decode failure reaches its exceptionCaught (log only), an idle event
closes the channel, everything else goes to the delegate."""

from __future__ import annotations

import logging

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.server.channel_pipeline import IdleStateEvent

log = logging.getLogger("fastbee.MqttMessageAdapter")


class MqttMessageAdapter:
    def __init__(self, delegate) -> None:
        self.messageDelegate = delegate  # noqa: N815

    # /** 客户端上报消息处理 */
    def channelRead0(self, context, message) -> None:  # noqa: N802
        # /*校验消息*/
        if message.decoderResult().isFailure():
            self.exceptionCaught(context, message.decoderResult().cause)
            return
        self.messageDelegate.process(context, message)

    # /** 客户端心跳处理 */
    def userEventTriggered(self, ctx, evt) -> None:  # noqa: N802, A002
        socketAddress = ctx.channel().remoteAddress()  # noqa: N806
        host = socketAddress.getAddress().getHostAddress()
        port = socketAddress.getPort()
        clientId = AttributeUtils.getClientId(ctx.channel())
        if isinstance(evt, IdleStateEvent):
            if evt.state in ("ALL_IDLE", "READER_IDLE", "WRITER_IDLE"):
                log.error("客户端id[%s] 客户端[%s]port:[%s]心跳超时!", clientId, host, port)
                # /*关闭通道*/
                ctx.close()
        else:
            raise NotImplementedError("the events netty forwards are only the idle ones here")

    # /** 处理消息异常情况 */
    def exceptionCaught(self, ctx, cause: Exception) -> None:  # noqa: N802, A002
        log.error("=>mqtt连接异常", exc_info=cause)
