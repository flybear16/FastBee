"""com.fastbee.data.quartz.JobInvokeUtil (springboot/fastbee-open-api/src/main/java/com/fastbee/data/quartz/JobInvokeUtil.java):
任务执行工具 — the device job's actions turned into ThingsModelSimpleItems and published."""

from __future__ import annotations

from fastbee.app.common.core.thingsModel.things_model_simple_item import ThingsModelSimpleItem
from fastbee.app.iot.domain.device_job import DeviceJob
from fastbee.app.iot.model.action import Action
from fastbee.fastjson import parse_array
from fastbee.web import container
from fastbee.web.errors import NullPointerException

_message_publish = None  # the static IMqttMessagePublish field, resolved on first use


def _messagePublish():  # noqa: N802
    """获取消息推送接口: SpringUtils.getBean(IMqttMessagePublish.class), once, as the static field is."""
    global _message_publish
    if _message_publish is None:
        _message_publish = container.bean("com.fastbee.mq.service.IMqttMessagePublish")
    return _message_publish


def _unbox(value) -> int:
    """An Integer the Java code compares unboxed: null is a NullPointerException."""
    if value is None:
        raise NullPointerException(None)
    return value


class JobInvokeUtil:
    @staticmethod
    def invokeMethod(deviceJob: DeviceJob) -> None:  # noqa: N802
        """执行方法"""
        _unbox(deviceJob.jobType)  # == on the Integer jobType unboxes it
        if deviceJob.jobType == 1:
            print("------------------------执行定时任务-----------------------------")
            actions: list[Action] | None = parse_array(deviceJob.actions, Action)
            propertys: list[ThingsModelSimpleItem] = []
            functions: list[ThingsModelSimpleItem] = []
            for index in range(len(actions)):
                model = ThingsModelSimpleItem()
                model.id = actions[index].id
                model.value = actions[index].value
                model.remark = "设备定时"
                if actions[index].type == 1:
                    propertys.append(model)
                elif actions[index].type == 2:
                    functions.append(model)
            # 发布属性
            if len(propertys) > 0:
                _messagePublish().publishProperty(deviceJob.productId, deviceJob.serialNumber, propertys, 0)
            # 发布功能
            if len(functions) > 0:
                _messagePublish().publishFunction(deviceJob.productId, deviceJob.serialNumber, functions, 0)

        elif deviceJob.jobType == 2:

            # 设备告警：a firing does nothing
            pass

        elif deviceJob.jobType == 3:
            print("------------------------定时执行场景联动-----------------------------")
            actions: list[Action] | None = parse_array(deviceJob.actions, Action)
            for index in range(len(actions)):
                model = ThingsModelSimpleItem()
                model.id = actions[index].id
                model.value = actions[index].value
                model.remark = "场景联动定时触发"
                if actions[index].type == 1:
                    propertys = [model]
                    _messagePublish().publishProperty(
                        actions[index].productId, actions[index].serialNumber, propertys, 0
                    )
                elif actions[index].type == 2:
                    functions = [model]
                    _messagePublish().publishFunction(
                        actions[index].productId, actions[index].serialNumber, functions, 0
                    )
