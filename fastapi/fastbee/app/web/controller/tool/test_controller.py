"""com.fastbee.web.controller.tool.TestController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/tool/TestController.java):
the swagger sample CRUD over a map the process keeps: two users at start, changed by whoever
calls it, back to the start when the backend restarts."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.r import R
from fastbee.app.web.controller.tool.user_entity import UserEntity


class TestController(BaseController):
    def __init__(self) -> None:
        self.users: dict[int, UserEntity] = {  # the static map of the Java class
            1: UserEntity(userId=1, username="admin", password="admin123", mobile="15888888888"),
            2: UserEntity(userId=2, username="ry", password="admin123", mobile="15666666666"),
        }

    def userList(self) -> R:  # noqa: N802
        """获取用户列表"""
        return R.ok(list(self.users.values()))

    def getUser(self, userId: int) -> R:  # noqa: N802
        """获取用户详细"""
        if self.users and userId in self.users:
            return R.ok(self.users[userId])
        return R.fail("用户不存在")

    def save(self, user: UserEntity) -> R:
        """新增用户: the fields as form or query parameters."""
        if user is None or user.userId is None:
            return R.fail("用户ID不能为空")
        self.users[user.userId] = user
        return R.ok()

    def update(self, user: UserEntity) -> R:
        """更新用户: the fields as a JSON body; the user moves to the end of the map."""
        if user is None or user.userId is None:
            return R.fail("用户ID不能为空")
        if not self.users or user.userId not in self.users:
            return R.fail("用户不存在")
        self.users.pop(user.userId, None)
        self.users[user.userId] = user
        return R.ok()

    def delete(self, userId: int) -> R:
        """删除用户信息"""
        if self.users and userId in self.users:
            self.users.pop(userId, None)
            return R.ok()
        return R.fail("用户不存在")
