"""com.fastbee.common.core.mq.DeviceReportBo (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/DeviceReportBo.java):
设备上报, the report a PUBLISH hands to the uplink processing.  Written in the generator's
style; a later tools/gen_domain.py run takes this file over."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class DeviceReportBo(JavaBean):
    __java_name__ = "com.fastbee.common.core.mq.DeviceReportBo"

    __fields__ = (
        # 设备编号或IMEI号
        Field('serialNumber', 'String', None, 'serialNumber'),
        # 产品ID
        Field('productId', 'Long', None, 'productId'),
        # 4G物联网卡CCID
        Field('ccId', 'String', None, 'ccId'),
        # topic
        Field('topicName', 'String', None, 'topicName'),
        # mqtt消息中的packetId
        Field('packetId', 'Long', None, 'packetId'),
        # 上报时间
        Field('platformDate', 'Date', None, 'platformDate'),
        # 物模型类型 1=-属性，2-功能，3-事件
        Field('type', 'ThingsModelType', None, 'type'),
        # 上报数据
        Field('data', 'byte[]', None, 'data'),
        # 1-设备数据上报 2- 下发指令给设备，设备应答数据
        Field('reportType', 'Integer', None, 'reportType'),
        # 消息id
        Field('messageId', 'String', None, 'messageId'),
        # modbus协议消息回调,记录数据
        Field('prop', 'PropRead', None, 'prop'),
        # 解析后组装好的数据
        Field('valuesInput', 'ThingsModelValuesInput', None, 'valuesInput'),
        # 处理的消息服务类型
        Field('serverType', 'ServerType', None, 'serverType'),
        Field('slaveId', 'Integer', None, 'slaveId'),
        # 是否设备回复数据
        Field('isReply', 'Boolean', False, 'isReply'),
        # 设备回复消息
        Field('replyMessage', 'String', None, 'replyMessage'),
        # 设备回复状态
        Field('status', 'FunctionReplyStatus', None, 'status'),
        # 寄存器地址
        Field('address', 'int', 0, 'address'),
        Field('protocolCode', 'String', None, 'protocolCode'),
    )
