"""com.fastbee.data.controller.wechat.WeChatController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/wechat/WeChatController.java):
微信相关模块, the mobile and mini program logins and the bind endpoints."""

from __future__ import annotations

from fastbee.app.common.constant import constants
from fastbee.app.common.utils import string_utils
from fastbee.web import container
from fastbee.web.errors import ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult
from fastbee.web.servlet import HttpServletRequest, HttpServletResponse


class WeChatController:
    def __init__(self) -> None:
        self.weChatService = container.bean("com.fastbee.iot.wechat.WeChatService")

    def mobileLogin(  # noqa: N802  # 移动应用微信登录
        self, request: HttpServletRequest, weChatLoginBody
    ) -> AjaxResult:
        return AjaxResult.success(
            self.weChatService.mobileLogin(weChatLoginBody, request.getHeader(constants.LANGUAGE))
        )

    def miniLogin(  # noqa: N802  # 小程序微信登录
        self, request: HttpServletRequest, weChatLoginBody
    ) -> AjaxResult:
        weChatLoginResult = self.weChatService.miniLogin(
            weChatLoginBody, request.getHeader(constants.LANGUAGE)
        )
        return AjaxResult.success(weChatLoginResult)

    def bind(self, wxBindReqVO) -> AjaxResult:  # 小程序、移动应用微信绑定
        if string_utils.isEmpty(wxBindReqVO.sourceClient):
            raise ServiceException(message("wechat.verify.type.null"))
        return self.weChatService.bind(wxBindReqVO)

    def cancelBind(self, wxCancelBindReqVO) -> AjaxResult:  # noqa: N802  # 取消所有微信绑定
        if wxCancelBindReqVO.verifyType is None:
            raise ServiceException(message("wechat.verify.type.null"))
        return self.weChatService.cancelBind(wxCancelBindReqVO)

    def getWxBindQr(self, httpServletRequest) -> AjaxResult:  # noqa: N802  # 网站应用获取微信绑定二维码信息
        # 返回二维码信息
        return self.weChatService.getWxBindQr(httpServletRequest)

    def wxBindCallback(  # noqa: N802  # 网站应用内微信扫码绑定回调地址
        self,
        code: str | None,
        state: str | None,
        wxBindId: str | None,
        httpServletRequest: HttpServletRequest,
        httpServletResponse: HttpServletResponse,
    ) -> None:
        # 回调接口
        httpServletResponse.sendRedirect(
            self.weChatService.wxBindCallback(
                code, state, wxBindId, httpServletRequest, httpServletResponse
            )
        )

    def getWxBindMsg(self, wxBindMsgId: str | None) -> AjaxResult:  # noqa: N802  # 网站应用获取微信绑定结果信息
        if string_utils.isEmpty(wxBindMsgId):
            return AjaxResult.error(message("wechat.bind.message.id.null"))
        # 返回二维码信息
        return self.weChatService.getWxBindMsg(wxBindMsgId)
