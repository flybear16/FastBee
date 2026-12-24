"""com.fastbee.common.core.mq.DeviceStatusBo (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/DeviceStatusBo.java):
设备状态, what a connect or disconnect reports into the device cache.  Written in the
generator's style; a later tools/gen_domain.py run takes this file over."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class DeviceStatusBo(JavaBean):
    __java_name__ = "com.fastbee.common.core.mq.DeviceStatusBo"

    __fields__ = (
        # 设备客户端id
        Field('serialNumber', 'String', None, 'serialNumber'),
        # 是否活跃
        Field('status', 'DeviceStatus', None, 'status'),
        # 消息时间
        Field('timestamp', 'Date', None, 'timestamp'),
        # host
        Field('hostName', 'String', None, 'hostName'),
        # port
        Field('port', 'Integer', None, 'port'),
        Field('ip', 'String', None, 'ip'),
    )
