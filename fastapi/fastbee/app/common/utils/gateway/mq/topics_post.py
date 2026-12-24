"""com.fastbee.common.utils.gateway.mq.TopicsPost (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/gateway/mq/TopicsPost.java):
the topics a client may subscribe to, as getAllPost answers them."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class TopicsPost(JavaBean):
    __java_name__ = "com.fastbee.common.utils.gateway.mq.TopicsPost"

    __fields__ = (
        Field('topics', 'String[]', None, 'topics'),
        Field('qos', 'int[]', None, 'qos'),
    )
