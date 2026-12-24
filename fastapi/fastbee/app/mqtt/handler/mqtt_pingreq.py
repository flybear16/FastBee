"""com.fastbee.mqtt.handler.MqttPingreq (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/handler/MqttPingreq.java):
客户端Ping消息应答."""

from __future__ import annotations

import logging

from fastbee.app.base.util.attribute_utils import AttributeUtils
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.app.mqtt.handler.adapter.mqtt_message_delegate import MqttHandler

log = logging.getLogger("fastbee.MqttPingreq")


class MqttPingreq(MqttHandler):
    # @Process(type = MqttMessageType.PINGREQ)
    PROCESS_TYPE = MqttMessageType.PINGREQ

    def handler(self, ctx, message) -> None:  # noqa: N802, A002
        # /*获取客户端id*/
        clientId = AttributeUtils.getClientId(ctx.channel())
        try:
            # log.debug("=>客户端:{},心跳信息", clientId);
            # /*更新客户端ping时间*/
            from fastbee.app.mqtt.manager.client_manager import ClientManager
            from fastbee.app.mqtt.manager.response_manager import ResponseManager
            from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

            ClientManager.updatePing(clientId)
            # /*响应设备的ping消息*/
            pingResp = MqttMessageUtils.buildPingResp()  # noqa: N806
            ResponseManager.sendMessage(pingResp, clientId, True)
        except Exception as e:  # noqa: BLE001
            log.error("=>客户端:%s,ping异常:%s", clientId, e)
