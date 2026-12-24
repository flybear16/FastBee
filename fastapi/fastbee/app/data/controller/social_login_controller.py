"""com.fastbee.data.controller.SocialLoginController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/SocialLoginController.java):
第三方登录接口, the render/callback redirects and the bind endpoints."""

from __future__ import annotations

from fastbee.app.common.constant import constants
from fastbee.web import container
from fastbee.web.jackson import AjaxResult
from fastbee.web.servlet import HttpServletRequest, HttpServletResponse


class SocialLoginController:
    def __init__(self) -> None:
        self.iSocialLoginService = container.bean("com.fastbee.iot.service.ISocialLoginService")

    def renderAuth(  # noqa: N802  # 微信登录跳转二维码
        self, httpServletResponse: HttpServletResponse, httpServletRequest: HttpServletRequest, source: str
    ) -> None:
        # 生成授权页面
        httpServletResponse.sendRedirect(
            self.iSocialLoginService.renderAuth(source, httpServletRequest)
        )

    def login(  # 微信登录扫码回调api
        self,
        source: str,
        authCallback,
        httpServletResponse: HttpServletResponse,
        httpServletRequest: HttpServletRequest,
    ) -> None:
        # 回调接口
        httpServletResponse.sendRedirect(
            self.iSocialLoginService.callback(source, authCallback, httpServletRequest)
        )

    def checkBindId(self, bindId: str) -> AjaxResult:  # noqa: N802  # 检查bindId
        return self.iSocialLoginService.checkBindId(bindId)

    def getErrorMsg(self, errorId: str) -> AjaxResult:  # noqa: N802  # 获取errorMsg
        return self.iSocialLoginService.getErrorMsg(errorId)

    def socialLogin(  # noqa: N802  # 跳转登录api
        self, request: HttpServletRequest, loginId: str
    ) -> AjaxResult:
        # 生成授权页面
        return self.iSocialLoginService.socialLogin(loginId, request.getHeader(constants.LANGUAGE))

    def bindLogin(  # noqa: N802  # 绑定登录方法
        self, request: HttpServletRequest, bindLoginBody
    ) -> AjaxResult:
        return self.iSocialLoginService.bindLogin(bindLoginBody, request.getHeader(constants.LANGUAGE))

    def bindRegister(  # noqa: N802  # 注册绑定
        self, request: HttpServletRequest, bindRegisterBody
    ) -> AjaxResult:
        return self.iSocialLoginService.bindRegister(
            bindRegisterBody, request.getHeader(constants.LANGUAGE)
        )
