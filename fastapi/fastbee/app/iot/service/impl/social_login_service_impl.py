"""com.fastbee.iot.service.impl.SocialLoginServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/SocialLoginServiceImpl.java):
render and callback of the third-party login, the bind ids over Redis, and the bind login and
register."""

from __future__ import annotations

import logging

from fastbee.app.common.constant import constants
from fastbee.app.common.constant.http_status import NO_MESSAGE_ALERT, USER_NO_EXIST
from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.common.utils.bean.bean_utils import copyProperties
from fastbee.app.common.utils.security_utils import matchesPassword
from fastbee.app.common.utils.sign import md5_utils
from fastbee.app.iot.domain.social_user import SocialUser
from fastbee.app.iot.model.login.bind_id_value import BindIdValue
from fastbee.app.iot.model.login.login_id_value import LoginIdValue
from fastbee.app.iot.model.register_user_input import RegisterUserInput
from fastbee.app.iot.service.impl.just_auth import AuthException, AuthStateUtils, RandomUtil
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult

log = logging.getLogger("fastbee.social")

BIND_EXPIRE_TIME = 60 * 60
LOGIN_SOCIAL_EXPIRE_TIME = 60
ONLINE_STATUS = "0"  # 1 offline
DEL_FLAG = "0"  # 1 offline

# redis key: uuid+source
BIND_REDIS_KEY = "login:bind:user:"
# redis key : userId+random 32
LOGIN_SOCIAL_REDIS_KEY = "login:social:user:"
# redis key : msg+ code+currentTime
LOGIN_ERROR_MSG_REDIS_KEY = "login:error:msg:"
# redis key : userId+random 32
WX_BIND_REDIS_KEY = "wx:bind:user:"

HTTPS = "https://"


def java_str(value: str | None) -> str:
    """Java's string concat: a null becomes the four letters."""
    return "null" if value is None else value


class SocialLoginServiceImpl:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.iSysConfigService = container.bean("com.fastbee.system.service.ISysConfigService")
        self.tokenService = container.bean("com.fastbee.framework.web.service.TokenService")
        self.sysRegisterService = container.bean(
            "com.fastbee.framework.web.service.SysRegisterService"
        )
        self.sysLoginService = container.bean("com.fastbee.framework.web.service.SysLoginService")
        self.iSysUserService = container.bean("com.fastbee.system.service.ISysUserService")
        self.iAuthRequestFactory = container.bean("com.fastbee.iot.service.IAuthRequestFactory")
        self.iSocialUserService = container.bean("com.fastbee.iot.service.ISocialUserService")
        self.toolService = container.bean("com.fastbee.iot.service.IToolService")

    def renderAuth(self, source: str, httpServletRequest) -> str:  # noqa: N802
        authRequestWrap = None
        try:
            authRequestWrap = self.iAuthRequestFactory.getAuthRequest(source)
            self.checkSocialPlatform(authRequestWrap.socialPlatform)
            return authRequestWrap.authRequest.authorize(AuthStateUtils.createState())
        except AuthException as authException:
            # 返回错误信息
            log.error("", exc_info=authException)
            if authRequestWrap is not None:
                errorId = self.genErrorId(authException.message)
                return java_str(authRequestWrap.socialPlatform.errorMsgUri) + errorId
            else:
                return (
                    httpServletRequest.getProtocol()
                    + httpServletRequest.getServerName()
                    + str(httpServletRequest.getServerPort())
                )
        except Exception as exception:
            # 这类错误 直接不返回，重定向到主页
            log.error("", exc_info=exception)
            return HTTPS + httpServletRequest.getServerName()

    def callback(self, source: str, authCallback, httpServletRequest) -> str:  # noqa: N802
        authRequestWrap = None
        try:
            authRequestWrap = self.iAuthRequestFactory.getAuthRequest(source)
            self.checkSocialPlatform(authRequestWrap.socialPlatform)
            authResponse = authRequestWrap.authRequest.login(authCallback)
            bindId = None
            loginId = None
            if authResponse.ok():
                authUser = authResponse.data
                socialUser = self.findSocialUser(authUser.uuid, authUser.source)
                # 同一开放平台下(unionid唯一)如果有其他应用已经微信登录绑定了账号，则直接绑定该账号登录
                bindSysUserId = None
                unionId = authUser.rawUserInfo.get("unionid")
                if (socialUser is None or socialUser.sysUserId is None) and string_utils.isNotEmpty(
                    unionId
                ):
                    bindSysUserId = self.iSocialUserService.selectSysUserIdByUnionId(unionId)
                self.createOrUpdateSocialUser(socialUser, authUser, source, bindSysUserId)
                if bindSysUserId is not None:
                    socialUser = SocialUser()
                    socialUser.sysUserId = bindSysUserId
                if socialUser is None:
                    # 第一次登录
                    bindId = self.genBindId(authUser)
                elif socialUser.sysUserId is None or socialUser.sysUserId <= 0:
                    # 初次绑定
                    bindId = self.genBindId(authUser)
                else:
                    # 查看是否已经绑定
                    sysUser = self.iSysUserService.selectUserById(socialUser.sysUserId)
                    if sysUser is None:
                        bindId = self.genBindId(authUser)
                    else:
                        # 直接登录跳转
                        loginId = self.genLoginId(sysUser)
                if string_utils.isNotEmpty(bindId):
                    return java_str(authRequestWrap.socialPlatform.bindUri) + bindId
                else:
                    return java_str(authRequestWrap.socialPlatform.redirectLoginUri) + loginId
            else:
                log.error("登录授权异常,code:%s, msg:%s", authResponse.code, authResponse.msg)
                errorId = self.genErrorId(authResponse.msg)
                return java_str(authRequestWrap.socialPlatform.errorMsgUri) + errorId
        except AuthException as authException:
            # 返回错误信息
            log.error("", exc_info=authException)
            if authRequestWrap is not None:
                errorId = self.genErrorId(authException.message)
                return java_str(authRequestWrap.socialPlatform.errorMsgUri) + errorId
            else:
                return httpServletRequest.getServerName() + str(httpServletRequest.getServerPort())
        except Exception as exception:
            log.error("", exc_info=exception)
            return HTTPS + httpServletRequest.getServerName()

    def checkBindId(self, bindId: str) -> AjaxResult:  # noqa: N802
        ajax = AjaxResult.success()
        ajax.put("bindAccount", False)
        if string_utils.isEmpty(bindId):
            return ajax
        bindValue = self.redisCache.getCacheObject(BIND_REDIS_KEY + bindId)
        if bindValue is None:
            return ajax
        ajax.put("bindAccount", True)
        return AjaxResult.success(bindId)

    def getErrorMsg(self, errorId: str) -> AjaxResult:  # noqa: N802
        errorMsg = self.redisCache.getCacheObject(LOGIN_ERROR_MSG_REDIS_KEY + errorId)
        if string_utils.isEmpty(errorMsg):
            return AjaxResult.error("", code=NO_MESSAGE_ALERT)
        else:
            return AjaxResult.error(errorMsg)

    def socialLogin(self, loginId: str, language: str | None) -> AjaxResult:  # noqa: N802
        ajax = AjaxResult.success()
        loginKey = LOGIN_SOCIAL_REDIS_KEY + loginId
        loginIdValue = self.redisCache.getCacheObject(loginKey)
        if loginIdValue is not None:
            # login
            token = self.sysLoginService.redirectLogin(
                loginIdValue.username, loginIdValue.password, language
            )
            ajax.put(constants.TOKEN, token)
        else:
            log.info("loginId:%s ", loginId)
            return AjaxResult.error("数据错误", code=NO_MESSAGE_ALERT)
        return ajax

    def bindLogin(self, bindLoginBody, language: str | None) -> AjaxResult:  # noqa: N802
        bindValue = self.redisCache.getCacheObject(BIND_REDIS_KEY + bindLoginBody.bindId)
        socialUser = self.findSocialUser(bindValue.uuid, bindValue.source)
        checkAjax = self.checkSocialUser(socialUser, bindLoginBody.bindId)  # noqa: N806
        if checkAjax is not None:
            return checkAjax
        ajax = AjaxResult.success()
        # 检查账号是否已经绑定微信
        sysUser = self.iSysUserService.selectUserByUserName(bindLoginBody.username)
        if sysUser is None:
            # 单独返回code用户不存在,给前端处理
            return AjaxResult.error(message("socialLogin.user.not.exist"), code=USER_NO_EXIST)
        # 自定义一下密码错误的提示
        if not matchesPassword(bindLoginBody.password, sysUser.password):
            raise ServiceException(message("password.fail"))
        socialUserList = self.iSocialUserService.selectBySysUserId(sysUser.userId)
        if socialUserList:
            raise ServiceException(
                message("socialLogin.account.already.bind.other.wechat.please.unbind")
            )
        # 生成令牌
        token = self.sysLoginService.login(
            bindLoginBody.username,
            bindLoginBody.password,
            bindLoginBody.code,
            bindLoginBody.uuid,
            language,
        )
        loginUser = self.tokenService.getLoginUserByToken(token)
        # 绑定和更新
        updateSocialUser = SocialUser()
        updateSocialUser.sysUserId = loginUser.userId
        updateSocialUser.status = "1"
        updateSocialUser.socialUserId = socialUser.socialUserId
        self.iSocialUserService.updateSocialUser(updateSocialUser)
        ajax.put(constants.TOKEN, token)
        self.redisCache.deleteObject(BIND_REDIS_KEY + bindLoginBody.bindId)
        return ajax

    def bindRegister(self, bindRegisterBody, language: str | None) -> AjaxResult:  # noqa: N802
        if not ("true" == self.iSysConfigService.selectConfigByKey("sys.account.registerUser")):
            return AjaxResult.error("当前系统没有开启注册功能！")
        bindValue = self.redisCache.getCacheObject(BIND_REDIS_KEY + bindRegisterBody.bindId)
        socialUser = self.findSocialUser(bindValue.uuid, bindValue.source)
        checkAjax = self.checkSocialUser(socialUser, bindRegisterBody.bindId)  # noqa: N806
        if checkAjax is not None:
            return checkAjax

        ajax = AjaxResult.success()
        registerUserInput = RegisterUserInput()
        copyProperties(bindRegisterBody, registerUserInput)
        msg = self.toolService.register(registerUserInput)
        if string_utils.isNotEmpty(msg):
            return AjaxResult.error(msg)
        sysUser = self.iSysUserService.selectUserByUserName(bindRegisterBody.username)
        # 绑定和更新
        updateSocialUser = SocialUser()
        updateSocialUser.sysUserId = sysUser.userId
        updateSocialUser.status = "1"
        updateSocialUser.socialUserId = socialUser.socialUserId
        self.iSocialUserService.updateSocialUser(updateSocialUser)
        self.redisCache.deleteObject(BIND_REDIS_KEY + bindRegisterBody.bindId)
        # 生成令牌
        token = self.sysLoginService.redirectLogin(sysUser.userName, sysUser.password, language)
        ajax.put(constants.TOKEN, token)
        return ajax

    def checkSocialPlatform(self, socialPlatform) -> None:  # noqa: N802
        if socialPlatform is not None:
            # (!getStatus().equals(ONLINE_STATUS) || !getDelFlag().equals(DEL_FLAG)): a null
            # status or delFlag dereferences null before the comparison reads
            if socialPlatform.status is None or socialPlatform.delFlag is None:
                raise NullPointerException()
            if socialPlatform.status != ONLINE_STATUS or socialPlatform.delFlag != DEL_FLAG:
                raise AuthException(5000, "当前第三方登录平台被禁用")

    def findSocialUser(self, uuid: str, source: str):  # noqa: N802
        socialUser = SocialUser()
        socialUser.source = source
        socialUser.uuid = uuid
        socialUserList = self.iSocialUserService.selectSocialUserList(socialUser)
        return None if not socialUserList else socialUserList[0]

    def createOrUpdateSocialUser(  # noqa: N802
        self, socialUser, authUser, source: str, bindSysUserId: int | None
    ) -> None:
        if socialUser is not None:
            # 更新数据
            updateSocialUser = SocialUser()
            updateSocialUser.socialUserId = socialUser.socialUserId
            self.replaceSocialUser(updateSocialUser, authUser)
            updateSocialUser.updateBy = "System"
            updateSocialUser.updateTime = date_utils.getNowDate()
            updateSocialUser.sourceClient = source
            if socialUser.sysUserId is None and bindSysUserId is not None:
                updateSocialUser.sysUserId = bindSysUserId
                updateSocialUser.status = "1"
            self.iSocialUserService.updateSocialUser(updateSocialUser)
        else:
            # 创建
            saveSocialUser = SocialUser()
            self.replaceSocialUser(saveSocialUser, authUser)
            saveSocialUser.delFlag = "0"
            saveSocialUser.createBy = "System"
            saveSocialUser.createTime = date_utils.getNowDate()
            saveSocialUser.sourceClient = source
            if bindSysUserId is not None:
                saveSocialUser.sysUserId = bindSysUserId
                saveSocialUser.status = "1"
            else:
                saveSocialUser.status = "0"
            self.iSocialUserService.insertSocialUser(saveSocialUser)

    def replaceSocialUser(self, socialUser, authUser) -> None:  # noqa: N802
        socialUser.uuid = authUser.uuid
        socialUser.source = authUser.source
        socialUser.accessToken = authUser.token.accessToken
        # nullable
        socialUser.expireIn = int(authUser.token.expireIn)
        socialUser.refreshToken = authUser.token.refreshToken
        socialUser.openId = authUser.token.openId
        socialUser.uid = authUser.token.uid
        socialUser.accessCode = authUser.token.accessCode
        socialUser.unionId = authUser.token.unionId
        socialUser.code = authUser.token.code
        socialUser.avatar = authUser.avatar
        socialUser.username = authUser.username
        socialUser.nickname = authUser.nickname

    def genBindId(self, authUser) -> str:  # noqa: N802
        bindId = md5_utils.hash(authUser.uuid + authUser.source)
        key = BIND_REDIS_KEY + bindId
        bindIdValue = BindIdValue()
        bindIdValue.source = authUser.source
        bindIdValue.uuid = authUser.uuid
        self.redisCache.setCacheObject(key, bindIdValue, BIND_EXPIRE_TIME, "SECONDS")
        return bindId

    def genLoginId(self, sysUser) -> str:  # noqa: N802
        loginId = md5_utils.hash(str(sysUser.userId) + RandomUtil.randomString(32))
        key = LOGIN_SOCIAL_REDIS_KEY + loginId
        loginIdValue = LoginIdValue()
        loginIdValue.password = sysUser.password
        loginIdValue.username = sysUser.userName
        self.redisCache.setCacheObject(key, loginIdValue, LOGIN_SOCIAL_EXPIRE_TIME, "SECONDS")
        return loginId

    def genErrorId(self, msg: str | None) -> str:  # noqa: N802
        # msg + random: Java's string concat of a null is the four letters
        errorId = md5_utils.hash((msg if msg is not None else "null") + RandomUtil.randomString(32))
        key = LOGIN_ERROR_MSG_REDIS_KEY + errorId
        self.redisCache.setCacheObject(key, msg, LOGIN_SOCIAL_EXPIRE_TIME, "SECONDS")
        return errorId

    def genWxBindId(self, userId: int) -> str:  # noqa: N802
        wxBindId = md5_utils.hash(str(userId) + RandomUtil.randomString(32))
        key = WX_BIND_REDIS_KEY + wxBindId
        self.redisCache.setCacheObject(key, userId, 5, "MINUTES")
        return wxBindId

    def checkSocialUser(self, socialUser, bindId: str) -> AjaxResult | None:  # noqa: N802
        if socialUser is None:
            log.info("bindId不存在, bindId: %s", bindId)
            return AjaxResult.error(message("bind.account.not.exist"))
        else:
            return None
