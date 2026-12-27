"""com.fastbee.data.controller.DeviceController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/DeviceController.java):
设备管理: the devices, behind the data access guard."""

from __future__ import annotations

from functools import cmp_to_key
from typing import Any

from fastbee.app.common.constant.http_status import SUCCESS
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.collection.collection_utils import startPage
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.device import Device
from fastbee.app.iot.model.device_relate_user_input import DeviceRelateUserInput
from fastbee.app.iot.model.ThingsModelItem.things_model import ThingsModel
from fastbee.app.mqtt.service.impl.mqtt_message_publish_impl import MqttMessagePublishImpl
from fastbee.web import container
from fastbee.web.errors import NullPointerException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class DeviceController(BaseController):
    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")
        self.accessGuard = container.bean("com.fastbee.data.acl.IotDataAccessGuard")
        self.messagePublish: MqttMessagePublishImpl = container.bean(
            "com.fastbee.mqtt.service.impl.MqttMessagePublishImpl"
        )

    def list(self, device: Device) -> TableDataInfo:  # 查询设备列表
        self.startPage()
        return self.getDataTable(self.deviceService.selectDeviceList(device))

    def unAuthlist(self, device: Device) -> TableDataInfo:  # noqa: N802  # 查询未分配授权码设备列表
        self.startPage()
        return self.getDataTable(self.deviceService.selectUnAuthDeviceList(device))

    def listByGroup(self, device: Device) -> TableDataInfo:  # noqa: N802  # 查询分组可添加设备
        self.startPage()
        return self.getDataTable(self.deviceService.selectDeviceListByGroup(device))

    def shortList(self, device: Device) -> TableDataInfo:  # noqa: N802  # 查询设备简短列表，主页列表数据
        self.startPage()
        return self.getDataTable(self.deviceService.selectDeviceShortList(device))

    def allShortList(self) -> TableDataInfo:  # noqa: N802  # 查询所有设备简短列表
        return self.getDataTable(self.deviceService.selectAllDeviceShortList())

    def export(self, response, device: Device) -> None:  # 导出设备列表
        rows = self.deviceService.selectDeviceList(device)
        ExcelUtil(Device).exportExcel(response, rows, "设备数据")

    def getInfo(self, deviceId: int) -> AjaxResult:  # noqa: N802  # 获取设备详细信息
        self.accessGuard.assertDeviceAccessible(deviceId)
        return AjaxResult.success(self.deviceService.selectDeviceByDeviceId(deviceId))

    def deviceSynchronization(self, serialNumber: str) -> AjaxResult:  # noqa: N802  # 设备数据同步
        self.accessGuard.assertDeviceAccessibleBySerialNumber(serialNumber)
        return AjaxResult.success(self.messagePublish.deviceSynchronization(serialNumber))

    def getInfoBySerialNumber(self, serialNumber: str) -> AjaxResult:  # noqa: N802  # 根据设备编号详细信息
        self.accessGuard.assertDeviceAccessibleBySerialNumber(serialNumber)
        return AjaxResult.success(self.deviceService.selectDeviceBySerialNumber(serialNumber))

    def getDeviceStatistic(self) -> AjaxResult:  # noqa: N802  # 获取设备统计信息
        return AjaxResult.success(self.deviceService.selectDeviceStatistic())

    def getRunningStatusInfo(self, deviceId: int | None, slaveId: int | None) -> AjaxResult:  # noqa: N802
        # 获取设备详情和运行状态
        self.accessGuard.assertDeviceAccessible(deviceId)
        return AjaxResult.success(self.deviceService.selectDeviceRunningStatusByDeviceId(deviceId, slaveId))

    def getThingsModelValue(self, deviceId: int) -> AjaxResult:  # noqa: N802  # 查询设备物模型值
        self.accessGuard.assertDeviceAccessible(deviceId)
        return AjaxResult.success(self.deviceService.selectThingsModelValueByDeviceId(deviceId))

    def add(self, device: Device) -> AjaxResult:  # 新增设备
        return AjaxResult.success(self.deviceService.insertDevice(device))

    def relateUser(self, deviceRelateUserInput: DeviceRelateUserInput) -> AjaxResult:  # noqa: N802  # 设备关联用户
        if deviceRelateUserInput.userId is None or deviceRelateUserInput.userId <= 0:
            return AjaxResult.error(message("device.user.id.null"))
        if not deviceRelateUserInput.deviceNumberAndProductIds:
            return AjaxResult.error(message("device.product.id.null"))
        return self.deviceService.deviceRelateUser(deviceRelateUserInput)

    def edit(self, device: Device) -> AjaxResult:  # 修改设备
        self.accessGuard.assertDeviceAccessible(device.deviceId)
        return self.deviceService.updateDevice(device)

    def resetDeviceStatus(self, serialNumber: str) -> AjaxResult:  # noqa: N802  # 重置设备状态
        self.accessGuard.assertDeviceAccessibleBySerialNumber(serialNumber)
        device = Device()
        device.serialNumber = serialNumber
        return self.toAjax(self.deviceService.resetDeviceStatus(device.serialNumber))

    def remove(self, deviceIds: list) -> AjaxResult:  # 删除设备
        for deviceId in deviceIds:
            self.accessGuard.assertDeviceAccessible(deviceId)
        return self.toAjax(self.deviceService.deleteDeviceByDeviceId(deviceIds[0]))

    def generatorDeviceNum(self, type: int | None) -> AjaxResult:  # noqa: N802, A002  # 生成设备编号
        return AjaxResult.success("操作成功", self.deviceService.generationDeviceNum(type))

    def getGwDevCount(self, gwDevCode: str | None) -> AjaxResult:  # noqa: N802  # 子设备数量
        self.accessGuard.assertDeviceAccessibleBySerialNumber(gwDevCode)
        return AjaxResult.success(self.deviceService.getSubDeviceCount(gwDevCode))

    def getMqttConnectData(self, deviceId: int | None) -> AjaxResult:  # noqa: N802  # 获取设备MQTT连接参数
        return AjaxResult.success(self.deviceService.getMqttConnectData(deviceId))

    def listThingsModel(  # noqa: N802  # 查询变量概况
        self,
        pageNum: int | None,
        pageSize: int | None,
        deviceId: int | None,
        modelName: str | None,
        type: int | None,  # noqa: A002
        isMonitor: int | None,
        isReadonly: int | None,
    ) -> TableDataInfo:
        self.accessGuard.assertDeviceAccessible(deviceId)
        device = self.deviceService.selectDeviceByDeviceId(deviceId)
        if device is None:
            rspData = TableDataInfo()
            rspData.rows = None  # new TableDataInfo(): rows are null until set
            return rspData
        rspData = TableDataInfo()
        rspData.code = SUCCESS
        rspData.msg = "查询成功"
        thingsModelDTOList: list[ThingsModel] = self.deviceService.listThingsModel(deviceId)
        if not thingsModelDTOList:
            rspData.rows = thingsModelDTOList
            rspData.total = len(thingsModelDTOList)
            return rspData

        def by_name(model: ThingsModel) -> bool:
            if model.name is None:  # getName().contains(..)
                raise NullPointerException(None)
            return modelName in model.name

        predicateList: list[Any] = []
        if string_utils.isNotEmpty(modelName):
            predicateList.append(by_name)
        if type is not None:
            predicateList.append(lambda model: model.type == type)
        if isMonitor is not None:
            predicateList.append(lambda model: isMonitor == model.isMonitor)
        if isReadonly is not None:
            predicateList.append(lambda model: isReadonly == model.isReadonly)
            predicateList.append(lambda model: not (3 == model.type))
        stream = thingsModelDTOList
        for predicate in predicateList:
            stream = [model for model in stream if predicate(model)]

        # Comparator.comparing(getOrder).reversed().thenComparing(getId): the id is compared only
        # between models of one order, and a null order or id is a NullPointerException
        def compare(left: ThingsModel, right: ThingsModel) -> int:
            if left.order is None or right.order is None:
                raise NullPointerException(None)
            if left.order != right.order:
                return -1 if left.order > right.order else 1
            if left.id is None or right.id is None:
                raise NullPointerException(None)
            return (left.id > right.id) - (left.id < right.id)

        filterList = sorted(stream, key=cmp_to_key(compare))

        if filterList:
            rspData.rows = startPage(filterList, pageNum, pageSize)
        else:
            rspData.rows = []
        rspData.total = len(filterList)
        return rspData
