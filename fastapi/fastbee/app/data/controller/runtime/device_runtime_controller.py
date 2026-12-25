"""com.fastbee.data.controller.runtime.DeviceRuntimeController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/runtime/DeviceRuntimeController.java):
设备运行时: service invocation, its reply, the runtime state and the invocation log."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.mq.invoke_req_dto import InvokeReqDto
from fastbee.app.common.enums.things_model_type import getType
from fastbee.app.common.utils.string_utils import isEmpty
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.jackson import AjaxResult, TableDataInfo


class DeviceRuntimeController(BaseController):
    def __init__(self) -> None:
        self.functionInvoke = container.bean("com.fastbee.mq.service.IFunctionInvoke")
        self.runtimeService = container.bean("com.fastbee.iot.service.IDeviceRuntimeService")

    def invoke(self, reqDto: InvokeReqDto) -> AjaxResult:  # 服务下发
        # new JSONObject(getRemoteCommand()): copying a null map into the JSONObject is a
        # NullPointerException here, before the invocation — the answer is msg null, code 500
        if reqDto.remoteCommand is None:
            raise NullPointerException(None)
        reqDto.value = dict(reqDto.remoteCommand)
        message_id = self.functionInvoke.invokeNoReply(reqDto)
        return AjaxResult.success(message_id)

    def reply(
        self, serialNumber: str | None, messageId: str | None
    ) -> AjaxResult:  # 根据messageId查询服务回执
        if isEmpty(messageId) or isEmpty(serialNumber):
            raise ServiceException("消息id为空")
        return AjaxResult.success()  # TODO - 根据消息id查询

    def runState(  # 实时状态
        self,
        serialNumber: str | None,
        type: int | None,
        productId: int | None,
        slaveId: int | None,  # noqa: A002
    ) -> AjaxResult:
        model_type = getType(type)
        log_list = self.runtimeService.runtimeBySerialNumber(serialNumber, model_type, productId, slaveId)
        return AjaxResult.success(log_list)

    def funcLog(self, serialNumber: str | None) -> TableDataInfo:  # 设备服务下发日志
        self.startPage()
        return self.getDataTable(self.runtimeService.runtimeReply(serialNumber))
