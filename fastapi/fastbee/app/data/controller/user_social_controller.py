"""com.fastbee.data.controller.UserSocialController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/UserSocialController.java):
用户社交账户api: bind, bindId, unbind."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.web import container
from fastbee.web.jackson import AjaxResult


class UserSocialController(BaseController):
    def __init__(self) -> None:
        self.iUserSocialProfileService = container.bean("com.fastbee.iot.service.IUserSocialProfileService")

    def bindUser(self, bindId: str) -> AjaxResult:  # noqa: N802  # 绑定
        return self.iUserSocialProfileService.bindUser(bindId, self.getUserId())

    def bind(self, platform: str) -> AjaxResult:  # 绑定跳转
        return self.iUserSocialProfileService.bindSocialAccount(platform)

    def unbind(self, socialUserId: int) -> AjaxResult:  # 解绑
        return self.iUserSocialProfileService.unbindSocialAccount(socialUserId, self.getUserId())
