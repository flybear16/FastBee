"""com.fastbee.common.core.mq.DeviceReport (springboot/fastbee-common/src/main/java/com/fastbee/common/core/mq/DeviceReport.java):
设备上行数据model, the decoded report the protocol hands on (a Message subclass)."""

from __future__ import annotations

from typing import Any

from fastbee.web.jackson import Field, JavaBean


class Message(JavaBean):
    """com.fastbee.common.core.protocol.Message, the base of DeviceReport."""

    __java_name__ = "com.fastbee.common.core.protocol.Message"

    __fields__ = (
        # /*获取客户端id*/ /*消息类型*/ /*消息流水号*/ /**消息通道id*/ — public fields of the base
        Field('clientId', 'String', None),
        Field('messageId', 'String', None),
        Field('serNo', 'String', None),
        Field('channelId', 'String', None),
    )


class DeviceReport(Message):
    __java_name__ = "com.fastbee.common.core.mq.DeviceReport"

    __fields__ = (
        # /** 设备编号 */
        Field('serialNumber', 'String', None, 'serialNumber'),
        # /** 产品ID */
        Field('productId', 'Long', None, 'productId'),
        # /** 平台时间 */
        Field('platformDate', 'Date', None, 'platformDate'),
        Field('hexAddress', 'String', None, 'hexAddress'),
        # /** 物模型标识符 */
        Field('identifier', 'String', None, 'identifier'),
        # /** 消息id */
        Field('messageId', 'String', None, 'messageId'),
        # /** 设备主动上报的消息体 key 物模型Identifier value 物模型设备对应值 */
        Field('valuesInput', 'ThingsModelValuesInput', None, 'valuesInput'),
        Field('serNo', 'String', None, 'serNo'),
        # /** 值是否监控，如果监控表示需要历史存储,该值来自物模型 */
        Field('isMonitor', 'Integer', None, 'isMonitor'),
        # /** ================网关子设备==================== */
        Field('subDeviceCodes', 'List<String>', None, 'subDeviceCodes'),
        Field('subDeviceMessages', 'List<SubDeviceMessage>', None, 'subDeviceMessages'),
        # /** ================回调数据==================== */ /** 是否设备回复数据 */
        Field('isReply', 'Boolean', False, 'isReply'),
        # /** 设备回复消息 */
        Field('replyMessage', 'String', None, 'replyMessage'),
        # /** 设备回复状态 */
        Field('status', 'FunctionReplyStatus', None, 'status'),
        # /** 从机编号 */
        Field('slaveId', 'Integer', None, 'slaveId'),
        # /** 服务器类型 */
        Field('serverType', 'ServerType', None, 'serverType'),
        # /** 寄存器地址 */
        Field('address', 'int', 0, 'address'),
        Field('protocolCode', 'String', None, 'protocolCode'),
        Field('userId', 'Long', None, 'userId'),
        Field('userName', 'String', None, 'userName'),
        Field('deviceName', 'String', None, 'deviceName'),
    )

    def __init__(self) -> None:
        super().__init__()
        self.data: Any = None  # the byte[] the JSON protocol read (no field in Java's model)
