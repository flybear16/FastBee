"""com.fastbee.base.session.Session (springboot/fastbee-server/base-server/src/main/java/com/fastbee/base/session/Session.java):
会话, the record one connected client keeps in the session store.

The channel-bound parts (channel, handlerContext, sessionManager, remover, remoteAddress, the
reactive request machinery) belong to the broker phase; the store and the client list read the
scalar fields, so only those are fields here.  ``connect`` is the broker phase's constructor."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class Session(JavaBean):
    __java_name__ = "com.fastbee.base.session.Session"

    __fields__ = (
        Field('clientId', 'String', None, 'clientId'),
        Field('productId', 'String', None, 'productId'),
        Field('creationTime', 'long', 0, 'creationTime'),
        Field('lastAccessTime', 'long', 0, 'lastAccessTime'),
        Field('sessionId', 'String', None, 'sessionId'),
        Field('keepAlive', 'int', 60, 'keepAlive'),
        Field('cleanSession', 'Boolean', False, 'cleanSession'),
        Field('username', 'String', None, 'username'),
        Field('connected', 'Boolean', False, 'connected'),
        Field('keepAliveMax', 'int', 120, 'keepAliveMax'),
        Field('topicName', 'String', None, 'topicName'),
        Field('topics', 'List', None, 'topics'),
        Field('topicCount', 'Integer', None, 'topicCount'),
        Field('connected_at', 'Date', None, 'connected_at', 'yyyy-MM-dd HH:mm:ss'),
        Field('ip', 'String', None, 'ip'),
        Field('serverType', 'ServerType', None, 'serverType'),
    )

    def __init__(self, **values) -> None:
        super().__init__(**values)
        # the channel-bound members the broker phase carries; the client list never reads them
        self.udp = False
        self.serialNo = 0
