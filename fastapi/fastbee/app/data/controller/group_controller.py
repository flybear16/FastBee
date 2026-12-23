"""com.fastbee.data.controller.GroupController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/GroupController.java):
设备分组, a CRUD list behind @PreAuthorize with an Excel export."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.group import Group
from fastbee.app.iot.model.device_group_input import DeviceGroupInput
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class GroupController(BaseController):
    def __init__(self) -> None:
        self.groupService = container.bean("com.fastbee.iot.service.IGroupService")

    def list(self, group: Group) -> TableDataInfo:  # 查询设备分组列表
        self.startPage()
        return self.getDataTable(self.groupService.selectGroupList(group))

    def export(self, response, group: Group) -> None:  # 导出设备分组列表
        rows = self.groupService.selectGroupList(group)
        ExcelUtil(Group).exportExcel(response, rows, "设备分组数据")

    def getInfo(self, groupId: int) -> AjaxResult:  # noqa: N802  # 获取设备分组详细信息
        return AjaxResult.success(self.groupService.selectGroupByGroupId(groupId))

    def getDeviceIds(self, groupId: int) -> AjaxResult:  # noqa: N802  # 获取分组下的所有关联设备ID数组
        return AjaxResult.success(self.groupService.selectDeviceIdsByGroupId(groupId))

    def add(self, group: Group) -> AjaxResult:  # 新增设备分组
        return self.toAjax(self.groupService.insertGroup(group))

    def updateDeviceGroups(self, input: DeviceGroupInput) -> AjaxResult:  # noqa: A002  # 更新分组下的关联设备
        return self.toAjax(self.groupService.updateDeviceGroups(input))

    def edit(self, group: Group) -> AjaxResult:  # 修改设备分组
        return self.toAjax(self.groupService.updateGroup(group))

    def remove(self, groupIds: list) -> AjaxResult:  # 删除设备分组
        return self.toAjax(self.groupService.deleteGroupByGroupIds(groupIds))
