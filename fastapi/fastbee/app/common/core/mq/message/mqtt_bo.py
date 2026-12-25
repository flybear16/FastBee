"""com.fastbee.common.core.mq.message.MqttBo (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/message/MqttBo.java):
a message as the simulation sends it on."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class MqttBo(JavaBean):
    __java_name__ = "com.fastbee.common.core.mq.message.MqttBo"

    __fields__ = (
        # /*主题*/
        Field('topic', 'String', None, 'topic'),
        # /*数据*/
        Field('data', 'String', None, 'data'),
        # /*消息质量*/
        Field('qos', 'int', 1, 'qos'),
        # /*发送方向*/
        Field('direction', 'String', None, 'direction'),
        # /*时间*/
        Field('ts', 'Date', None, 'ts'),
    )
