"""com.fastbee.data.controller.datacenter.DataCenterController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/datacenter/DataCenterController.java):
数据中心."""

from __future__ import annotations

from fastbee.app.common.utils import string_utils
from fastbee.app.iot.model.data_center_param import DataCenterParam
from fastbee.app.iot.model.device_history_param import DeviceHistoryParam
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult


class DataCenterController:
    def __init__(self) -> None:
        self.dataCenterService = container.bean("com.fastbee.iot.service.IDataCenterService")

    def deviceHistory(self, deviceHistoryParam: DeviceHistoryParam) -> AjaxResult:  # noqa: N802  # 查询设备的历史数据
        if string_utils.isEmpty(deviceHistoryParam.serialNumber):
            return AjaxResult.error(message("please.select.device"))
        json_object = self.dataCenterService.deviceHistory(deviceHistoryParam)
        return AjaxResult.success(json_object)

    def countThingsModelInvoke(self, dataCenterParam: DataCenterParam) -> AjaxResult:  # noqa: N802  # 统计设备物模型指令下发数量
        if string_utils.isEmpty(dataCenterParam.serialNumber):
            return AjaxResult.error(message("please.incoming.serialNumber"))
        rows = self.dataCenterService.countThingsModelInvoke(dataCenterParam)
        return AjaxResult.success(rows)
