"""com.fastbee.iot.service.impl.ToolServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ToolServiceImpl.java):
the random strings a new product's MQTT credentials and a new device's number are made of, the
register the social bind endpoints call, and the device MQTT authentication the broker's HTTP
callback reaches."""

from __future__ import annotations

import logging
import random
import time
from typing import Any

from fastbee.app.common.constant import constants
from fastbee.app.common.constant.cache_constants import CAPTCHA_CODE_KEY
from fastbee.app.common.constant.user_constants import (
    NOT_UNIQUE,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    UNIQUE,
    USERNAME_MAX_LENGTH,
    USERNAME_MIN_LENGTH,
)
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.date_utils import getNowDate
from fastbee.app.common.utils.security_utils import encryptPassword
from fastbee.app.iot.model.authenticate_input_model import AuthenticateInputModel
from fastbee.app.iot.model.mqtt_authentication_model import MqttAuthenticationModel
from fastbee.app.iot.util.aes_utils import decrypt as _aes_decrypt
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import (
    CaptchaException,
    CaptchaExpireException,
    JavaError,
    NullPointerException,
)
from fastbee.web.i18n import message
from fastbee.web.servlet import ResponseEntity
from fastbee.web.text import java_parse_long, java_split

log = logging.getLogger("fastbee")

OK = 200  # org.springframework.http.HttpStatus.OK


class ToolServiceImpl:
    def __init__(self) -> None:
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self._device_service_bean = None  # the @Lazy IDeviceService, resolved on first use
        self.deviceAuthLimiter = container.bean("com.fastbee.iot.security.MqttDeviceAuthLimiter")
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        self.userMapper = container.bean("com.fastbee.system.mapper.SysUserMapper")
        self.productAuthorizeMapper = container.bean("com.fastbee.iot.mapper.ProductAuthorizeMapper")

    def getStringRandom(self, length: int) -> str:  # noqa: N802
        """生成随机数字和字母: at every step a letter (A to Z) or a digit with equal chance."""
        val = ""
        for _ in range(length):
            charOrNum = random.randint(0, 1)  # nextInt(2) % 2
            if charOrNum == 0:
                val += chr(random.randint(0, 25) + 65)
            else:
                val += str(random.randint(0, 9))
        return val

    def generateRandomHex(self, length: int) -> str:  # noqa: N802
        """生成任意长度 HEX格式字符串: a D, then length - 1 uppercase hex digits."""
        return "D" + "".join("%X" % random.randint(0, 15) for _ in range(1, length))

    @transactional  # @Transactional(rollbackFor = Exception.class)
    def register(self, registerBody: Any) -> str:  # noqa: N802  # 注册
        msg = ""
        username = registerBody.username
        password = registerBody.password
        phonenumber = registerBody.phonenumber
        from fastbee.app.common.core.domain.entity.sys_user import SysUser

        sysUser = SysUser()
        sysUser.userName = username

        captchaEnabled = self.configService.selectCaptchaEnabled()
        # 验证码开关
        if captchaEnabled:
            self.validateCaptcha(username, registerBody.code, registerBody.uuid)

        if string_utils.isEmpty(username):
            msg = "用户名不能为空"
        elif string_utils.isEmpty(password):
            msg = "用户密码不能为空"
        elif _length(username) < USERNAME_MIN_LENGTH or _length(username) > USERNAME_MAX_LENGTH:
            msg = "账户长度必须在2到20个字符之间"
        elif _length(password) < PASSWORD_MIN_LENGTH or _length(password) > PASSWORD_MAX_LENGTH:
            msg = "密码长度必须在5到20个字符之间"
        elif not self.userService.checkUserNameUnique(sysUser):
            msg = "保存用户'" + username + "'失败，注册账号已存在"
        elif not self.checkPhoneUnique(phonenumber):
            msg = "保存用户'" + username + "'失败，注册手机号码已存在"
        else:
            sysUser.nickName = username
            sysUser.phonenumber = phonenumber
            sysUser.password = encryptPassword(registerBody.password)
            regFlag = self.userService.registerUser(sysUser)
            # 分配普通用户角色(1=超级管理员，2=设备租户，3=普通用户，4=游客)
            roleIds = [3]
            self.userService.insertUserAuth(sysUser.userId, roleIds)
            if not regFlag:
                msg = "注册失败,请联系系统管理人员"
            else:
                from fastbee.app.framework.manager.async_manager import me
                from fastbee.app.framework.manager.factory.async_factory import AsyncFactory

                me().execute(
                    AsyncFactory.recordLogininfor(
                        username, constants.REGISTER, message("user.register.success")
                    )
                )
        return msg

    @transactional  # @Transactional(rollbackFor = Exception.class)
    def registerNoCaptcha(self, registerBody: Any):  # noqa: N802
        from fastbee.app.framework.manager.async_manager import me
        from fastbee.app.framework.manager.factory.async_factory import AsyncFactory
        from fastbee.app.iot.model.register_user_output import RegisterUserOutput

        registerUserOutput = RegisterUserOutput()
        msg = ""
        username = registerBody.username
        password = registerBody.password
        phonenumber = registerBody.phonenumber
        from fastbee.app.common.core.domain.entity.sys_user import SysUser

        sysUser = SysUser()
        sysUser.userName = username

        if string_utils.isEmpty(username):
            msg = "用户名不能为空"
        elif string_utils.isEmpty(password):
            msg = "用户密码不能为空"
        elif _length(username) < USERNAME_MIN_LENGTH or _length(username) > USERNAME_MAX_LENGTH:
            msg = "账户长度必须在2到20个字符之间"
        elif _length(password) < PASSWORD_MIN_LENGTH or _length(password) > PASSWORD_MAX_LENGTH:
            msg = "密码长度必须在5到20个字符之间"
        elif not self.userService.checkUserNameUnique(sysUser):
            msg = "保存用户'" + username + "'失败，注册账号已存在"
        elif not self.checkPhoneUnique(phonenumber):
            msg = "保存用户'" + username + "'失败，注册手机号码已存在"
        else:
            sysUser.nickName = username
            sysUser.phonenumber = phonenumber
            sysUser.password = encryptPassword(registerBody.password)
            regFlag = self.userService.registerUser(sysUser)
            # 分配普通用户角色(1=超级管理员，2=设备租户，3=普通用户，4=游客)
            roleIds = [3]
            self.userService.insertUserAuth(sysUser.userId, roleIds)
            registerUserOutput.sysUserId = sysUser.userId
            if not regFlag:
                msg = "注册失败,请联系系统管理人员"
            else:
                me().execute(
                    AsyncFactory.recordLogininfor(
                        username, constants.REGISTER, message("user.register.success")
                    )
                )
        registerUserOutput.msg = msg
        return registerUserOutput

    def checkPhoneUnique(self, phonenumber: str | None) -> bool:  # noqa: N802
        """校验手机号码是否唯一"""

        info = self.userMapper.checkPhoneUnique(phonenumber)
        if info is not None:
            return NOT_UNIQUE
        return UNIQUE

    def validateCaptcha(self, username: str | None, code: str | None, uuid: str | None) -> None:  # noqa: N802
        """校验验证码"""
        verifyKey = CAPTCHA_CODE_KEY + string_utils.nvl(uuid, "")
        captcha = self.redisCache.getCacheObject(verifyKey)
        self.redisCache.deleteObject(verifyKey)
        if captcha is None:
            raise CaptchaExpireException()
        if code is None:  # code.equalsIgnoreCase(captcha) on a null dereferences
            raise NullPointerException()
        if code.lower() != captcha.lower():
            raise CaptchaException()

    def selectUserList(self, user: Any) -> list:  # noqa: N802
        """根据条件分页查询用户列表"""
        return self.userService.selectUserList(user)

    # 设备简单认证
    def simpleMqttAuthentication(self, mqttModel: Any, productModel: Any) -> ResponseEntity:  # noqa: N802
        # 1=简单认证，2=加密认证，3=简单+加密认证
        if productModel.vertificateMethod != 1 and productModel.vertificateMethod != 3:
            return self.returnUnauthorized(mqttModel, "设备简单认证，设备对应产品不支持简单认证")
        passwordArray = java_split(mqttModel.password, "&")
        if _unbox(productModel.isAuthorize) == 1 and len(passwordArray) != 2:
            return self.returnUnauthorized(mqttModel, "设备简单认证，产品启用授权码后，密码格式为：密码 & 授权码")
        mqttPassword = passwordArray[0]
        authCode = passwordArray[1] if len(passwordArray) == 2 else ""
        # 验证用户名
        if mqttModel.userName != productModel.mqttAccount:
            return self.returnUnauthorized(mqttModel, "设备简单认证，设备mqtt用户名错误")
        # 验证密码
        if mqttPassword != productModel.mqttPassword:
            return self.returnUnauthorized(mqttModel, "设备简单认证，设备mqtt密码错误")
        # 验证授权码
        if _unbox(productModel.isAuthorize) == 1:
            # 授权码验证和处理
            resultMessage = self.authCodeProcess(authCode, mqttModel, productModel)
            if resultMessage != "":
                return self.returnUnauthorized(mqttModel, resultMessage)
        if productModel.deviceId is not None and productModel.deviceId != 0:
            if productModel.status == 2:
                return self.returnUnauthorized(mqttModel, "设备简单认证，设备处于禁用状态")
            log.info("-----------设备简单认证成功,clientId:" + mqttModel.clientId + "---------------")
            return ResponseEntity("ok", OK)
        # 自动添加设备
        result = self._device_service().insertDeviceAuto(mqttModel.deviceNumber, mqttModel.userId, mqttModel.productId)
        if result == 1:
            log.info("-----------设备简单认证成功,并自动添加设备到系统，clientId:" + mqttModel.clientId + "---------------")
            return ResponseEntity("ok", OK)
        return self.returnUnauthorized(mqttModel, "设备简单认证，自动添加设备失败")

    # 设备加密认证
    def encryptAuthentication(self, mqttModel: Any, productModel: Any) -> ResponseEntity:  # noqa: N802
        # 1=简单认证，2=加密认证，3=简单+加密认证
        if productModel.vertificateMethod != 2 and productModel.vertificateMethod != 3:
            return self.returnUnauthorized(mqttModel, "设备加密认证，设备对应产品不支持加密认证")
        decryptPassword = _aes_decrypt(mqttModel.password, productModel.mqttSecret)  # noqa: N806
        if decryptPassword is None or decryptPassword == "":
            return self.returnUnauthorized(mqttModel, "设备加密认证，mqtt密码解密失败")
        passwordArray = java_split(decryptPassword, "&")
        if len(passwordArray) != 2 and len(passwordArray) != 3:
            # 密码加密格式 password & expireTime (& authCode 可选)
            return self.returnUnauthorized(mqttModel, "设备加密认证，mqtt密码加密格式为：密码 & 过期时间 & 授权码，其中授权码为可选")
        mqttPassword = passwordArray[0]
        expireTime = java_parse_long(passwordArray[1])  # Long.valueOf: NumberFormatException out  # noqa: N806
        authCode = passwordArray[2] if len(passwordArray) == 3 else ""
        # 验证用户名
        if mqttModel.userName != productModel.mqttAccount:
            return self.returnUnauthorized(mqttModel, "设备加密认证，设备mqtt用户名错误")
        # 验证密码
        if mqttPassword != productModel.mqttPassword:
            return self.returnUnauthorized(mqttModel, "设备加密认证，设备mqtt密码错误")
        # 验证过期时间
        if expireTime < _now_millis():
            return self.returnUnauthorized(mqttModel, "设备加密认证，设备mqtt密码已过期")
        # 验证授权码
        if _unbox(productModel.isAuthorize) == 1:
            # 授权码验证和处理
            resultMessage = self.authCodeProcess(authCode, mqttModel, productModel)
            if resultMessage != "":
                return self.returnUnauthorized(mqttModel, resultMessage)
        # 设备状态验证 （1-未激活，2-禁用，3-在线，4-离线）
        if productModel.deviceId is not None and productModel.deviceId != 0:
            if productModel.status == 2:
                return self.returnUnauthorized(mqttModel, "设备加密认证，设备处于禁用状态")
            log.info("-----------设备加密认证成功,clientId:" + mqttModel.clientId + "---------------")
            return ResponseEntity("ok", OK)
        # 自动添加设备
        result = self._device_service().insertDeviceAuto(mqttModel.deviceNumber, mqttModel.userId, mqttModel.productId)
        if result == 1:
            log.info("-----------设备加密认证成功,并自动添加设备到系统，clientId:" + mqttModel.clientId + "---------------")
            return ResponseEntity("ok", OK)
        return self.returnUnauthorized(mqttModel, "设备加密认证，自动添加设备失败")

    # 整合设备认证接口
    def clientAuth(self, clientid: str, username: str, password: str, peer: str | None) -> ResponseEntity:  # noqa: N802
        # 设备端认证：加密认证（E）和简单认证（S，配置的账号密码认证）
        clientArray = java_split(clientid, "&")
        if (
            len(clientArray) != 4
            or clientArray[0] == ""
            or clientArray[1] == ""
            or clientArray[2] == ""
            or clientArray[3] == ""
        ):
            return self._invalidDeviceClientId(peer, clientid, username, password)
        deviceNumber = clientArray[1]
        try:
            productId = java_parse_long(clientArray[2])  # noqa: N806
            userId = java_parse_long(clientArray[3])  # noqa: N806
        except JavaError:  # the NumberFormatException Long.valueOf raises
            return self._invalidDeviceClientId(peer, clientid, username, password)
        request = MqttAuthenticationModel(
            clientId=clientid,
            userName=username,
            password=password,
            deviceNumber=deviceNumber,
            productId=productId,
            userId=userId,
        )
        keys = self.deviceAuthLimiter.failureKeys(peer, productId, deviceNumber)
        if self.deviceAuthLimiter.isBlocked(keys):
            return self.returnUnauthorized(request, "设备 MQTT 认证失败次数过多，请稍后重试")
        try:
            result = self._authenticate_device(clientArray[0], request)
        except JavaError as error:  # the NumberFormatException Long.valueOf raises
            if error.java_class != "java.lang.NumberFormatException":
                raise
            result = self.returnUnauthorized(request, "设备 MQTT 认证字段格式错误")
        if result.status != OK:
            self.deviceAuthLimiter.recordFailure(keys)
        return result

    def _invalidDeviceClientId(  # noqa: N802
        self, peer: str | None, clientId: str, username: str, password: str  # noqa: N803, A002
    ) -> ResponseEntity:
        keys = self.deviceAuthLimiter.failureKeys(peer, 0, "")
        if not self.deviceAuthLimiter.isBlocked(keys):
            self.deviceAuthLimiter.recordFailure(keys)
        return self.returnUnauthorized(
            MqttAuthenticationModel(clientId=clientId, userName=username, password=password),
            "设备mqtt客户端Id格式为：认证类型 & 设备编号 & 产品ID & 用户ID",
        )

    def _authenticate_device(self, authType: str, request: MqttAuthenticationModel) -> ResponseEntity:  # noqa: N802
        # 产品认证信息
        model = self._device_service().selectProductAuthenticate(
            AuthenticateInputModel(serialNumber=request.deviceNumber, productId=request.productId)
        )
        if model is None:
            return self.returnUnauthorized(request, "设备认证，通过产品ID查询不到信息")
        if model.productStatus != 2:
            # 产品必须为发布状态：1-未发布，2-已发布
            return self.returnUnauthorized(request, "设备认证，设备对应产品还未发布")

        if authType == "S":
            return self.simpleMqttAuthentication(request, model)
        if authType == "E":
            return self.encryptAuthentication(request, model)
        return self.returnUnauthorized(request, "设备认证，认证类型有误")

    def clientAuthv5(self, clientid: str, username: str, password: str, peer: str | None) -> ResponseEntity:  # noqa: N802
        response = self.clientAuth(clientid, username, password, peer)
        ret = {}
        ret["is_superuser"] = False
        ret["result"] = "allow" if response.status == OK else "deny"
        return ResponseEntity(ret, OK)

    # 授权码认证和处理
    def authCodeProcess(  # noqa: N802
        self, authCode: str, mqttModel: Any, productModel: Any
    ) -> str:
        message = ""
        if authCode == "":
            return "设备认证，设备授权码不能为空"
        from fastbee.app.iot.domain.product_authorize import ProductAuthorize

        # 查询授权码是否存在
        authorize = self.productAuthorizeMapper.selectFirstAuthorizeByAuthorizeCode(
            ProductAuthorize(authorizeCode=authCode, productId=productModel.productId)
        )
        if authorize is None:
            message = "设备认证，设备授权码错误"
            return message
        if authorize.serialNumber is not None and authorize.serialNumber != "":
            # 授权码已关联设备
            if authorize.serialNumber != productModel.serialNumber:
                message = "设备认证，设备授权码已经分配给其他设备"
                return message
        else:
            # 授权码未关联设备
            authorize.serialNumber = mqttModel.deviceNumber
            authorize.userId = mqttModel.userId
            authorize.userName = ""
            authorize.updateTime = getNowDate()
            # 状态（1-未使用，2-使用中）
            authorize.status = 2
            result = self.productAuthorizeMapper.updateProductAuthorize(authorize)
            if result != 1:
                message = "设备认证，设备授权码关联失败"
                return message
        return message

    # 返回认证信息
    def returnUnauthorized(self, mqttModel: Any, text: str) -> ResponseEntity:  # noqa: N802
        log.warning("MQTT 认证失败：%s，clientId=%s", text, mqttModel.clientId)
        return ResponseEntity("Unauthorized", 401)

    def _device_service(self):
        """the @Lazy IDeviceService: resolved on first use, Spring injects a proxy."""
        if self._device_service_bean is None:
            self._device_service_bean = container.bean("com.fastbee.iot.service.IDeviceService")
        return self._device_service_bean


def _length(text: str) -> int:
    """String.length(): UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def _unbox(value: int | None) -> int:
    """Integer == int in Java unboxes, a null is a NullPointerException."""
    if value is None:
        raise NullPointerException(None)
    return value


def _now_millis() -> int:
    return time.time_ns() // 1_000_000
