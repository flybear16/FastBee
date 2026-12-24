"""com.fastbee.common.utils.gateway.mq.Topics (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/gateway/mq/Topics.java)."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class Topics(JavaBean):
    __java_name__ = "com.fastbee.common.utils.gateway.mq.Topics"

    __fields__ = (
        Field('topicName', 'String', None, 'topicName'),
        Field('qos', 'Integer', 0, 'qos'),
        Field('desc', 'String', None, 'desc'),
    )
