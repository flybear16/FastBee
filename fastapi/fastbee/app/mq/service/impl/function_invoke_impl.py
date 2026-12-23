"""com.fastbee.mq.service.impl.FunctionInvokeImpl (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/service/impl/FunctionInvokeImpl.java):
服务调用: an invocation named by a snowflake id, handed to the broker's publish path."""

from __future__ import annotations

from fastbee.app.common.enums.things_model_type import ThingsModelType, getType
from fastbee.app.iot.util.snowflake_id_worker import SnowflakeIdWorker
from fastbee.web import container


class FunctionInvokeImpl:
    def __init__(self) -> None:
        self.mqttMessagePublish = container.bean("com.fastbee.mqtt.service.impl.MqttMessagePublishImpl")
        self.snowflakeIdWorker = SnowflakeIdWorker(2)

    def invokeNoReply(self, reqDto) -> str:  # noqa: N802
        """服务调用,设备不响应: the message id returned is the snowflake id the publish carries."""
        bo = _SendBo()
        _copy(reqDto, bo)
        message_id = str(self.snowflakeIdWorker.nextId())
        bo.messageId = message_id
        bo.type = getType(reqDto.type)
        self.mqttMessagePublish.funcSend(bo)
        return message_id


class _SendBo:
    """com.fastbee.common.core.mq.MQSendMessageBo, the fields the publish path reads."""

    def __init__(self) -> None:
        self.serialNumber = None
        self.identifier = None
        self.hexAddress = None
        self.command = None
        self.topicName = None
        self.productId = None
        self.type: ThingsModelType | None = None
        self.value = None
        self.protocolCode = None
        self.messageId = None
        self.serialNo = None
        self.slaveId = None
        self.showValue = None
        self.modelName = None
        self.code = None
        self.isShadow = None
        self.transport = None


_COPIED = (
    "serialNumber",
    "identifier",
    "productId",
    "value",
    "slaveId",
    "showValue",
    "modelName",
    "isShadow",
)


def _copy(source, target: _SendBo) -> None:
    """BeanUtils.copyBeanProp(bo, reqDto): the like-named properties."""
    for name in _COPIED:
        setattr(target, name, getattr(source, name))
