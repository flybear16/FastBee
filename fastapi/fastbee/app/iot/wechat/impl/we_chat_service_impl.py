"""com.fastbee.iot.wechat.impl.WeChatServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/wechat/impl/WeChatServiceImpl.java):
the mobile and mini program WeChat login and the bind endpoints.  The WeChat api is not
reachable in this deployment: every sendGet answers "" and JSON.parseObject("") is null, so the
flows stop at the user-certificate checks, the way the oracle's do."""

from __future__ import annotations

import logging
import time

from fastbee import fastjson
from fastbee.app.common.enums.social_platform_type import (
    SocialPlatformType,
    listWechatPlatform,
)
from fastbee.app.common.enums.verify_type_enum import VerifyTypeEnum
from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.common.utils.bean.bean_utils import copyProperties
from fastbee.app.common.utils.http.http_utils import sendGet, sendPost
from fastbee.app.common.utils.security_utils import getLoginUser, getUserId
from fastbee.app.common.utils.uuid import id_utils
from fastbee.app.common.wechat.we_chat_app_result import WeChatAppResult
from fastbee.app.common.wechat.we_chat_login_result import WeChatLoginResult
from fastbee.app.common.wechat.we_chat_mini_program_result import WeChatMiniProgramResult
from fastbee.app.common.wechat.we_chat_phone_info import WeChatPhoneInfo
from fastbee.app.common.wechat.we_chat_user_info import WeChatUserInfo
from fastbee.app.iot.domain.social_platform import SocialPlatform
from fastbee.app.iot.domain.social_user import SocialUser
from fastbee.app.iot.model.login.we_chat_login_qr_res import WeChatLoginQrRes
from fastbee.app.iot.model.register_user_input import RegisterUserInput
from fastbee.app.iot.service.impl.social_login_service_impl import (
    LOGIN_ERROR_MSG_REDIS_KEY,
    WX_BIND_REDIS_KEY,
)
from fastbee.fastjson import JSONObject
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult

log = logging.getLogger("fastbee.wechat")

# 移动应用登录获取用户access_token
WE_CHAT_APP_API_CODE_TO_ACCESS_TOKEN_URL = "https://api.weixin.qq.com/sns/oauth2/access_token"

# 小程序登录获取用户会话参数
WE_CHAT_MINI_PROGRAM_API_CODE_TO_ACCESS_TOKEN_URL = "https://api.weixin.qq.com/sns/jscode2session"

# 微信小程序获取access_token
WE_CHAT_MINI_PROGRAM_API_TO_ACCESS_TOKEN_URL = (
    "https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential"
)

# 获取用户信息
WE_CHAT_API_TO_USER_INFO_URL = "https://api.weixin.qq.com/sns/userinfo"

# 获取用户手机号信息
WE_CHAT_API_TO_USER_PHONE_INFO_URL = (
    "https://api.weixin.qq.com/wxa/business/getuserphonenumber?access_token="
)


def _java_str(value: str | None) -> str:
    """Java's string concat: a null becomes the four letters."""
    return "null" if value is None else value


def parseObject(text: str, expected: type):  # noqa: N802
    """JSON.parseObject(s, X.class): an empty answer is no JSON at all, so null."""
    return fastjson.loads(text, expected=expected)


class WeChatServiceImpl:
    def __init__(self) -> None:
        self.socialUserService = container.bean("com.fastbee.iot.service.ISocialUserService")
        self.sysUserService = container.bean("com.fastbee.system.service.ISysUserService")
        self.sysLoginService = container.bean("com.fastbee.framework.web.service.SysLoginService")
        self.socialPlatformService = container.bean(
            "com.fastbee.iot.service.ISocialPlatformService"
        )
        self.socialLoginService = container.bean("com.fastbee.iot.service.ISocialLoginService")
        self.toolService = container.bean("com.fastbee.iot.service.IToolService")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")

    def mobileLogin(self, weChatLoginBody, language: str | None) -> WeChatLoginResult:  # noqa: N802
        weChatLoginResult = WeChatLoginResult()
        socialPlatformType = SocialPlatformType.WECHAT_OPEN_MOBILE
        # 查询微信平台信息
        socialPlatform = self.socialPlatformService.selectSocialPlatformByPlatform(
            socialPlatformType.sourceClient
        )
        if socialPlatform is None:
            raise ServiceException(message("wechat.please.config.open.platform"))
        # 用户凭证code只能消费一次，前端调的uni.login有时会消费，然后直接就把获取到的信息传过来，不会消费的话就这里通过code拿
        if (
            string_utils.isEmpty(weChatLoginBody.accessToken)
            or string_utils.isEmpty(weChatLoginBody.openId)
            or string_utils.isEmpty(weChatLoginBody.unionId)
        ):
            weChatResult = self.getAccessTokenOpenId(weChatLoginBody.code, socialPlatform)
            if weChatResult is None or weChatResult.errCode is not None:
                raise ServiceException(message("wechat.user.certificate.gain.fail"))
            weChatLoginBody.accessToken = weChatResult.accessToken
            weChatLoginBody.refreshToken = weChatResult.refreshToken
            weChatLoginBody.expiresIn = weChatResult.expiresIn
            weChatLoginBody.openId = weChatResult.openId
            weChatLoginBody.unionId = weChatResult.unionId
            weChatLoginBody.scope = weChatResult.scope
        bindSysUserId: int | None
        # 查询用户第三方信息
        socialUser = self.socialUserService.selectOneByOpenIdAndUnionId(
            weChatLoginBody.openId, weChatLoginBody.unionId
        )
        if socialUser is not None and socialUser.sysUserId is not None:
            bindSysUserId = socialUser.sysUserId
        else:
            bindSysUserId = self.socialUserService.selectSysUserIdByUnionId(
                weChatLoginBody.unionId
            )
        nowDate = date_utils.getNowDate()
        uuid = id_utils.randomUUID()
        if socialUser is None:
            addSocialUser = SocialUser()
            addSocialUser.sysUserId = bindSysUserId
            addSocialUser.status = "0" if bindSysUserId is None else "1"
            addSocialUser.uuid = uuid
            addSocialUser.source = socialPlatform.platform.upper()
            addSocialUser.accessToken = weChatLoginBody.accessToken
            addSocialUser.expireIn = weChatLoginBody.expiresIn
            addSocialUser.refreshToken = weChatLoginBody.refreshToken
            addSocialUser.openId = weChatLoginBody.openId
            addSocialUser.unionId = weChatLoginBody.unionId
            addSocialUser.sourceClient = socialPlatform.platform
            addSocialUser.code = weChatLoginBody.code
            addSocialUser.createBy = "System"
            addSocialUser.createTime = nowDate
            # 获取微信用户信息
            weChatUserInfo = self.getWeChatUserInfo(
                weChatLoginBody.accessToken, weChatLoginBody.openId
            )
            if weChatUserInfo is not None:
                addSocialUser.unionId = weChatUserInfo.unionId
                addSocialUser.username = weChatUserInfo.nickname
                addSocialUser.nickname = weChatUserInfo.nickname
                addSocialUser.avatar = weChatUserInfo.headImgUrl
                addSocialUser.gender = weChatUserInfo.sex
            self.socialUserService.insertSocialUser(addSocialUser)
        else:
            updateSocialUser = SocialUser()
            copyProperties(socialUser, updateSocialUser)
            updateSocialUser.updateBy = "System"
            updateSocialUser.sysUserId = bindSysUserId
            updateSocialUser.status = "0" if bindSysUserId is None else "1"
            updateSocialUser.accessToken = weChatLoginBody.accessToken
            updateSocialUser.refreshToken = weChatLoginBody.refreshToken
            updateSocialUser.uuid = uuid
            self.socialUserService.updateSocialUser(updateSocialUser)
        # 没有绑定账号，需要去绑定系统账号,跳转到绑定页面
        if bindSysUserId is None:
            authUser = AuthUser()
            authUser.uuid = uuid
            authUser.source = socialPlatform.platform
            bindId = self.socialLoginService.genBindId(authUser)
            weChatLoginResult.bindId = bindId
        else:
            sysUser = self.sysUserService.selectUserById(bindSysUserId)
            if sysUser is None:
                raise ServiceException(message("user.not.exist"))
            token = self.sysLoginService.redirectLogin(sysUser.userName, sysUser.password, language)
            weChatLoginResult.token = token
        return weChatLoginResult

    def miniLogin(self, weChatLoginBody, language: str | None) -> WeChatLoginResult:  # noqa: N802
        # 使用微信手机号去登录不绑定微信，没有用户则用手机号自动注册一个登录，密码是手机号
        socialPlatformType = SocialPlatformType.WECHAT_OPEN_MINI_PROGRAM
        # 查询微信平台信息
        socialPlatform = self.socialPlatformService.selectSocialPlatformByPlatform(
            socialPlatformType.sourceClient
        )
        if socialPlatform is None:
            raise ServiceException(message("wechat.please.config.open.platform.mini"))
        if string_utils.isEmpty(weChatLoginBody.phoneCode):
            raise ServiceException(message("wechat.user.phone.certificate.gain.fail"))
        # 先获取token
        result = self.getAccessToken(socialPlatform)
        if result is None or string_utils.isEmpty(result.accessToken):
            raise ServiceException(message("wechat.user.certificate.gain.fail"))
        # 根据phoneCode获取用户手机号
        userPhoneInfo = self.getWechatUserPhoneInfo(weChatLoginBody.phoneCode, result.accessToken)
        if userPhoneInfo is None:
            raise ServiceException(message("wechat.user.phone.certificate.gain.fail"))
        if userPhoneInfo.errCode is None:  # getErrCode().equals("0") on a null dereferences
            raise NullPointerException()
        if "0" != userPhoneInfo.errCode:
            raise ServiceException(message("wechat.user.phone.certificate.gain.fail"))
        phoneNumber = userPhoneInfo.phoneInfo.phoneNumber
        sysUser = self.sysUserService.selectUserByPhoneNumber(phoneNumber)
        token: str
        weChatLoginResult = WeChatLoginResult()
        if sysUser is None:
            # 直接用手机号注册一个新用户，密码就是手机号
            registerUserInput = RegisterUserInput()
            registerUserInput.username = phoneNumber
            registerUserInput.phonenumber = phoneNumber
            registerUserInput.password = phoneNumber
            registerUserOutput = self.toolService.registerNoCaptcha(registerUserInput)
            if string_utils.isNotEmpty(registerUserOutput.msg):
                raise ServiceException(registerUserOutput.msg)
            token = self.sysLoginService.redirectLogin(phoneNumber, phoneNumber, language)
        else:
            token = self.sysLoginService.redirectLogin(sysUser.userName, sysUser.password, language)
        weChatLoginResult.token = token
        return weChatLoginResult

    def cancelBind(self, wxCancelBindReqVO) -> AjaxResult:  # noqa: N802  # 取消所有相关微信绑定
        loginUser = getLoginUser()
        if loginUser is None or loginUser.userId is None:
            raise ServiceException(message("wechat.please.login"))
        # 密码验证
        if VerifyTypeEnum.PASSWORD.verifyType == wxCancelBindReqVO.verifyType:
            if string_utils.isEmpty(wxCancelBindReqVO.password):
                raise ServiceException(message("wechat.please.enter.user.password"))
            validateResult = self.sysUserService.validatePassword(
                loginUser.user.password, wxCancelBindReqVO.password
            )
            if validateResult is False:
                raise ServiceException(message("wechat.cancelBind.password.fail"))
        # 解绑所有微信应用
        cancelBind = self.socialUserService.cancelBind(loginUser.userId, listWechatPlatform)
        return (
            AjaxResult.success(message("unbind.success"))
            if cancelBind >= 1
            else AjaxResult.error(message("unbind.fail"))
        )

    def bind(self, wxBindReqVO) -> AjaxResult:  # 小程序、移动应用微信绑定
        sysUserId = getUserId()
        if sysUserId is None:
            raise ServiceException(message("wechat.please.login"))
        openId = ""
        unionId = ""
        # 区分小程序绑定还是移动应用绑定
        if SocialPlatformType.WECHAT_OPEN_MOBILE.sourceClient == wxBindReqVO.sourceClient:
            if string_utils.isEmpty(wxBindReqVO.openId) or string_utils.isEmpty(wxBindReqVO.unionId):
                raise ServiceException(message("wechat.please.enter.wechat.user.info"))
            openId = wxBindReqVO.openId
            unionId = wxBindReqVO.unionId
        elif SocialPlatformType.WECHAT_OPEN_MINI_PROGRAM.sourceClient == wxBindReqVO.sourceClient:
            if string_utils.isEmpty(wxBindReqVO.code):
                raise ServiceException(message("wechat.please.enter.user.certificate"))
            # 查询微信平台信息
            socialPlatform = self.socialPlatformService.selectSocialPlatformByPlatform(
                SocialPlatformType.WECHAT_OPEN_MINI_PROGRAM.sourceClient
            )
            if socialPlatform is None:
                raise ServiceException(message("wechat.please.config.open.platform.mini"))
            weChatMiniProgramResult = self.codeToSession(wxBindReqVO.code, socialPlatform)
            if weChatMiniProgramResult is None or (
                string_utils.isEmpty(weChatMiniProgramResult.openId)
                and string_utils.isEmpty(weChatMiniProgramResult.unionId)
            ):
                raise ServiceException(message("wechat.gain.wechat.info.fail"))
            openId = weChatMiniProgramResult.openId
            unionId = weChatMiniProgramResult.unionId

        socialUser = self.socialUserService.selectOneByOpenIdAndUnionId(openId, unionId)
        bindResult: int
        socialUserList = self.socialUserService.selectBySysUserId(sysUserId)
        if socialUserList:
            return AjaxResult.success(message("bind.success"))
        if socialUser is not None:
            if socialUser.sysUserId is not None and sysUserId != socialUser.sysUserId:
                raise ServiceException(message("wechat.this.wechat.already.bind.other.account"))
            updateSocialUser = SocialUser()
            updateSocialUser.socialUserId = socialUser.socialUserId
            updateSocialUser.sysUserId = sysUserId
            updateSocialUser.status = "1"
            updateSocialUser.updateBy = "System"
            bindResult = self.socialUserService.updateSocialUser(updateSocialUser)
        else:
            nowDate = date_utils.getNowDate()
            uuid = id_utils.randomUUID()
            insertSocialUser = SocialUser()
            insertSocialUser.sysUserId = sysUserId
            insertSocialUser.status = "1"
            insertSocialUser.uuid = uuid
            insertSocialUser.source = wxBindReqVO.sourceClient.upper()
            insertSocialUser.sourceClient = wxBindReqVO.sourceClient
            insertSocialUser.openId = openId
            insertSocialUser.unionId = unionId
            insertSocialUser.delFlag = "0"
            insertSocialUser.createBy = "System"
            insertSocialUser.createTime = nowDate
            bindResult = self.socialUserService.insertSocialUser(insertSocialUser)
        # 绑定
        return (
            AjaxResult.success(message("bind.success"))
            if bindResult >= 1
            else AjaxResult.error(message("bind.fail"))
        )

    def getWxBindQr(self, httpServletRequest) -> AjaxResult:  # noqa: N802  # 网站应用获取微信绑定二维码信息
        sysUserId = getUserId()
        if sysUserId is None:
            raise ServiceException(message("wechat.please.login"))
        weChatLoginQrRes = WeChatLoginQrRes()
        socialPlatform = self.socialPlatformService.selectSocialPlatformByPlatform(
            SocialPlatformType.WECHAT_OPEN_WEB_BIND.sourceClient
        )
        if socialPlatform is None:
            raise ServiceException(
                message("wechat.please.config.open.platform.web.application.personal.bind.info")
            )
        weChatLoginQrRes.appid = socialPlatform.clientId
        weChatLoginQrRes.scope = "snsapi_login"
        weChatLoginQrRes.state = str(int(time.time() * 1000))
        wxBindId = self.socialLoginService.genWxBindId(sysUserId)
        url = _java_str(socialPlatform.redirectUri) + wxBindId
        weChatLoginQrRes.redirectUri = url
        return AjaxResult.success(weChatLoginQrRes)

    def wxBindCallback(  # noqa: N802  # 网站应用内微信扫码绑定回调地址
        self,
        code: str | None,
        state: str | None,
        wxBindId: str | None,
        httpServletRequest,
        httpServletResponse,
    ) -> str:
        socialPlatform = self.socialPlatformService.selectSocialPlatformByPlatform(
            SocialPlatformType.WECHAT_OPEN_WEB_BIND.sourceClient
        )
        if socialPlatform is None:
            serverName = httpServletRequest.getServerName()
            msgId = self.socialLoginService.genErrorId(
                message("wechat.please.config.open.platform.web.application.personal.bind.info")
            )
            return "https://" + serverName + "/user/profile?wxBindMsgId=" + msgId
        url = _java_str(socialPlatform.redirectLoginUri)
        # 获取临时票据 code
        log.info("code:%s", code)
        if string_utils.isEmpty(code):
            msgId = self.socialLoginService.genErrorId(
                message("wechat.you.cancel.or.not.gain.authorization.info")
            )
            return url + msgId
        sysUserId = self.redisCache.getCacheObject(WX_BIND_REDIS_KEY + wxBindId)
        if sysUserId is None:
            msgId = self.socialLoginService.genErrorId(
                message("wechat.the.qr.code.has.expired")
            )
            return url + msgId
        socialUserList = self.socialUserService.selectBySysUserId(sysUserId)
        if socialUserList:
            msgId = self.socialLoginService.genErrorId(
                message("wechat.your.account.already.bind.wechat")
            )
            return url + msgId
        # 组装获取accessToken的url
        weChatAppResult = self.getAccessTokenOpenId(code, socialPlatform)
        if (
            weChatAppResult is None
            or string_utils.isEmpty(weChatAppResult.accessToken)
            or string_utils.isEmpty(weChatAppResult.openId)
            or string_utils.isEmpty(weChatAppResult.unionId)
        ):
            msgId = self.socialLoginService.genErrorId(message("wechat.gain.wechat.info.fail"))
            return url + msgId
        bindUserId = self.socialUserService.selectSysUserIdByUnionId(weChatAppResult.unionId)
        if bindUserId is not None and bindUserId != sysUserId:
            msgId = self.socialLoginService.genErrorId(
                message("wechat.your.wechat.already.bind.other.account")
            )
            return url + msgId
        socialUser = self.socialUserService.selectOneByOpenIdAndUnionId(
            weChatAppResult.openId, weChatAppResult.unionId
        )
        if socialUser is None:
            socialUser = SocialUser()
        weChatUserInfo = self.getWeChatUserInfo(weChatAppResult.accessToken, weChatAppResult.openId)
        uuid = id_utils.randomUUID()
        nowDate = date_utils.getNowDate()
        if weChatUserInfo is None:  # weChatUserInfo.getOpenId() on the null the empty answer is
            raise NullPointerException()
        socialUser.uuid = uuid
        socialUser.accessToken = weChatAppResult.accessToken
        socialUser.refreshToken = weChatAppResult.refreshToken
        socialUser.openId = weChatUserInfo.openId
        socialUser.unionId = weChatUserInfo.unionId
        socialUser.sysUserId = sysUserId
        socialUser.status = "1"
        socialUser.nickname = weChatUserInfo.nickname
        socialUser.username = weChatUserInfo.nickname
        socialUser.avatar = weChatUserInfo.headImgUrl
        # 个人中心绑定这个也做了一个配置，标识设为了 wechat_open_web_bind,但其实都属于网站应用，所以这里还是改为使用wechat_open_web这个来记录来源吧,统一为网站来源，方便查询
        socialUser.source = SocialPlatformType.WECHAT_OPEN_WEB.sourceClient
        socialUser.sourceClient = SocialPlatformType.WECHAT_OPEN_WEB.sourceClient
        if socialUser.createTime is None:
            socialUser.createTime = nowDate
            socialUser.createBy = "System"
        socialUser.updateTime = nowDate
        socialUser.updateBy = "System"
        updateResult = (
            self.socialUserService.insertSocialUser(socialUser)
            if socialUser.socialUserId is None
            else self.socialUserService.updateSocialUser(socialUser)
        )
        msg = "绑定成功" if updateResult >= 1 else "绑定失败"
        msgId = self.socialLoginService.genErrorId(msg)
        return _java_str(url) + msgId

    def getWxBindMsg(self, wxBindMsgId: str | None) -> AjaxResult:  # noqa: N802  # 网站应用获取微信绑定结果信息
        errorMsg = self.redisCache.getCacheObject(LOGIN_ERROR_MSG_REDIS_KEY + wxBindMsgId)
        if string_utils.isEmpty(errorMsg):
            return AjaxResult.success()
        elif "绑定成功" == errorMsg:
            return AjaxResult.success(errorMsg)
        else:
            return AjaxResult.error(errorMsg)

    # ---------------------------------------------------------------- the WeChat api calls

    def getAccessTokenOpenId(self, code: str, socialPlatform: SocialPlatform) -> WeChatAppResult | None:  # noqa: N802
        # 移动应用获取微信用户accessToken
        url = (
            WE_CHAT_APP_API_CODE_TO_ACCESS_TOKEN_URL
            + "?appid="
            + socialPlatform.clientId
            + "&secret="
            + socialPlatform.secretKey
            + "&code="
            + code
            + "&grant_type=authorization_code"
        )
        s = sendGet(url)
        return parseObject(s, WeChatAppResult)

    def getWeChatUserInfo(self, accessToken: str, openId: str) -> WeChatUserInfo | None:  # noqa: N802
        # 移动应用获取微信用户信息
        url = WE_CHAT_API_TO_USER_INFO_URL + "?access_token=" + accessToken + "&openid=" + openId
        s = sendGet(url)
        return parseObject(s, WeChatUserInfo)

    def codeToSession(self, code: str, socialPlatform: SocialPlatform) -> WeChatMiniProgramResult | None:  # noqa: N802
        # 小程序获取微信用户登录信息
        url = (
            WE_CHAT_MINI_PROGRAM_API_CODE_TO_ACCESS_TOKEN_URL
            + "?appid="
            + socialPlatform.clientId
            + "&secret="
            + socialPlatform.secretKey
            + "&js_code="
            + code
            + "&grant_type=authorization_code"
        )
        s = sendGet(url)
        return parseObject(s, WeChatMiniProgramResult)

    def getWechatUserPhoneInfo(self, code: str, accessToken: str) -> WeChatPhoneInfo | None:  # noqa: N802
        # 小程序获取微信用户手机号
        url = WE_CHAT_API_TO_USER_PHONE_INFO_URL + accessToken
        map: dict = {}
        map["code"] = code
        s = sendPost(url, fastjson.dumps(map))
        return parseObject(s, WeChatPhoneInfo)

    def getAccessToken(self, socialPlatform: SocialPlatform) -> WeChatAppResult | None:  # noqa: N802
        # 小程序获取微信用户accessToken
        url = (
            WE_CHAT_MINI_PROGRAM_API_TO_ACCESS_TOKEN_URL
            + "&appid="
            + socialPlatform.clientId
            + "&secret="
            + socialPlatform.secretKey
        )
        s = sendGet(url)
        return parseObject(s, WeChatAppResult)


class AuthUser:
    """me.zhyd.oauth.model.AuthUser, only the two fields genBindId reads."""

    def __init__(self) -> None:
        self.uuid: str | None = None
        self.source: str | None = None
        self.token = None
        self.avatar = None
        self.username = None
        self.nickname = None
        self.rawUserInfo = JSONObject()
