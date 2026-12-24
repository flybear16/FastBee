"""com.fastbee.data.controller.media.SipConfigController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/SipConfigController.java):
sip系统配置Controller."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.sip.domain.sip_config import SipConfig
from fastbee.web import container
from fastbee.web.jackson import AjaxResult


class SipConfigController(BaseController):
    def __init__(self) -> None:
        self.sipConfigService = container.bean("com.fastbee.sip.service.ISipConfigService")

    def getInfo(self, productId: int, isDefault: bool) -> AjaxResult:  # noqa: N802
        # 获取产品下第一条sip系统配置详细信息
        sipConfig = (
            self.sipConfigService.GetDefaultSipConfig()
            if isDefault
            else self.sipConfigService.selectSipConfigByProductId(productId)
        )
        return AjaxResult.success(sipConfig)

    def add(self, sipConfig: SipConfig) -> AjaxResult:  # 新增sip系统配置
        return AjaxResult.success(self.sipConfigService.insertSipConfig(sipConfig))

    def edit(self, sipConfig: SipConfig) -> AjaxResult:  # 修改sip系统配置
        return self.toAjax(self.sipConfigService.updateSipConfig(sipConfig))

    def remove(self, ids: list) -> AjaxResult:  # 删除sip系统配置
        return self.toAjax(self.sipConfigService.deleteSipConfigByIds(ids))

    def removeByProductId(self, productIds: list) -> AjaxResult:  # 批量删除sip系统配置
        # 设备可能不存在通道，可以返回0
        result = self.sipConfigService.deleteSipConfigByProductIds(productIds)
        return AjaxResult.success(result)
