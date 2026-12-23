"""com.fastbee.iot.service.impl.GroupServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/GroupServiceImpl.java):
设备分组.  A tenant or a general user sees only their own groups; an admin sees everyone's
unless they filter by user."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils import date_utils, security_utils
from fastbee.app.iot.domain.group import Group
from fastbee.app.iot.model.device_group_input import DeviceGroupInput
from fastbee.app.iot.model.id_output import IdOutput
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import NullPointerException

TENANT = "tenant"
GENERAL = "general"


class GroupServiceImpl:
    def __init__(self) -> None:
        self.groupMapper = container.bean("com.fastbee.iot.mapper.GroupMapper")

    def selectGroupByGroupId(self, groupId: int | None) -> Any:  # noqa: N802
        return self.groupMapper.selectGroupByGroupId(groupId)

    def selectDeviceIdsByGroupId(self, groupId: int | None) -> list:  # noqa: N802
        items: list[IdOutput] = self.groupMapper.selectDeviceIdsByGroupId(groupId)
        return [item.id for item in items]

    def selectGroupList(self, group: Group) -> list:  # noqa: N802
        user = security_utils.getLoginUser().user
        roles = user.roles
        if group.userId is not None and group.userId != 0:
            pass  # 筛选自己分组（主要针对管理员）: setUserId(getUserId())
        else:
            if roles is None:  # roles.size()
                raise NullPointerException(None)
            for i in range(len(roles)):
                if roles[i].roleKey is None:  # getRoleKey().equals(..)
                    raise NullPointerException(None)
                # 租户和用户，只查看自己分组
                if roles[i].roleKey == TENANT or roles[i].roleKey == GENERAL:
                    group.userId = user.userId
                    break
        return self.groupMapper.selectGroupList(group)

    def insertGroup(self, group: Group) -> int:  # noqa: N802
        user = security_utils.getLoginUser().user
        group.userId = user.userId
        group.userName = user.userName
        group.createTime = date_utils.getNowDate()
        return self.groupMapper.insertGroup(group)

    def updateGroup(self, group: Group) -> int:  # noqa: N802
        group.updateTime = date_utils.getNowDate()
        return self.groupMapper.updateGroup(group)

    @transactional
    def updateDeviceGroups(self, input: DeviceGroupInput) -> int:  # noqa: A002
        # 删除分组下的所有关联设备
        self.groupMapper.deleteDeviceGroupByGroupIds([input.groupId])
        # 分组下添加关联设备
        if input.deviceIds is None:  # getDeviceIds().length
            raise NullPointerException(None)
        if len(input.deviceIds) > 0:
            self.groupMapper.insertDeviceGroups(input)
        return 1

    @transactional
    def deleteGroupByGroupIds(self, groupIds: list) -> int:  # noqa: N802
        # 删除设备分组
        self.groupMapper.deleteDeviceGroupByGroupIds(groupIds)
        # 删除分组
        return self.groupMapper.deleteGroupByGroupIds(groupIds)

    def deleteGroupByGroupId(self, groupId: int | None) -> int:  # noqa: N802
        return self.groupMapper.deleteGroupByGroupId(groupId)
