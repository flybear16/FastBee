"""com.fastbee.data.controller.ToolController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/ToolController.java):
the tool endpoints under /iot/tool: the register, the user selection list, the MQTT broker's
authentication and event callbacks, the clock, the file up- and download, the empty SDK zip, the
topic list and the protocol decode."""

from __future__ import annotations

import logging
import os

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.constant import constants
from fastbee.app.common.constant.cache_constants import LOGIN_TOKEN_KEY
from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.core.iot.response.de_code_bo import DeCodeBo
from fastbee.app.common.core.page import TableSupport
from fastbee.app.common.enums.device_status import DeviceStatus
from fastbee.app.common.utils import date_utils, security_utils, string_utils
from fastbee.app.common.utils.file import file_upload_utils, file_utils
from fastbee.app.common.utils.file.file_upload_utils import (
    DEFAULT_FILE_NAME_LENGTH,
    FileNameLengthLimitExceededException,
)
from fastbee.app.common.utils.gateway.guava_net import HostAndPort
from fastbee.app.common.utils.gateway.guava_net import isInetAddress as InetAddresses_isInetAddress  # noqa: N811
from fastbee.app.data.model.user_selection_item import UserSelectionItem
from fastbee.app.iot.domain.device import Device
from fastbee.app.iot.model.mqtt_authentication_model import MqttAuthenticationModel
from fastbee.app.iot.model.mqtt_client_connect_model import MqttClientConnectModel
from fastbee.app.iot.model.register_user_input import RegisterUserInput
from fastbee.mybatis import pagehelper
from fastbee.mybatis.pagehelper import SqlUtilError, to_under_score_case
from fastbee.security import jwt
from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import JavaError, NullPointerException
from fastbee.web.jackson import AjaxResult, TableDataInfo
from fastbee.web.servlet import HttpServletRequest, HttpServletResponse, ResponseEntity
from fastbee.web.text import java_parse_long, java_str

log = logging.getLogger("fastbee")

MQTT_CALLBACK_TOKEN_HEADER = "X-FastBee-Callback-Token"
MQTT_WEBHOOK_TOKEN_HEADER = "X-FastBee-Webhook-Token"
MAX_USER_LIST_PAGE_SIZE = 100

OK = 200  # org.springframework.http.HttpStatus.OK
UNAUTHORIZED = 401  # org.springframework.http.HttpStatus.UNAUTHORIZED


class ToolController(BaseController):
    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")  # noqa: N815
        self.messagePublish = container.bean("com.fastbee.mq.service.IMqttMessagePublish")  # noqa: N815
        self.mqttConfig = container.bean("com.fastbee.mqttclient.MqttClientConfig")  # noqa: N815
        self.toolService = container.bean("com.fastbee.iot.service.IToolService")  # noqa: N815
        self.secret = settings.get("token.secret")  # @Value("${token.secret}")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")  # noqa: N815
        self.deCodeService = container.bean("com.fastbee.common.ProtocolDeCodeService")  # noqa: N815
        self.mqttClient = container.bean("com.fastbee.mqttclient.PubMqttClient")  # noqa: N815

    def register(self, user: RegisterUserInput) -> AjaxResult:  # 用户注册
        msg = self.toolService.register(user)
        return self.success() if string_utils.isEmpty(msg) else self.error(msg)

    def list(  # 获取用户列表
        self,
        userId: int | None = None,  # noqa: N803
        userName: str | None = None,  # noqa: N803
        status: str | None = None,
        phonenumber: str | None = None,
        deptId: int | None = None,  # noqa: N803
        beginTime: str | None = None,  # params[beginTime]
        endTime: str | None = None,  # params[endTime]
    ) -> TableDataInfo:
        query = SysUser()
        query.userId = userId
        query.userName = userName
        query.status = status
        query.phonenumber = phonenumber
        query.deptId = deptId
        query.params["beginTime"] = beginTime
        query.params["endTime"] = endTime

        page = TableSupport.buildPageRequest()
        if page.pageSize is None:  # Math.min(int, int) unboxes the Integer
            raise NullPointerException(None)
        pageSize = max(1, min(page.pageSize, MAX_USER_LIST_PAGE_SIZE))  # noqa: N806
        order_by = _escape_order_by_sql(_get_order_by(page))
        pagehelper._arm(
            pagehelper.ArmedPage(
                page_num=1 if page.pageNum is None else page.pageNum,
                page_size=pageSize,
                order_by=order_by or None,
                reasonable=True if page.reasonable is None else page.reasonable,
            )
        )
        try:
            users = self.toolService.selectUserList(query)
            result = self.getDataTable(users)
            result.rows = [_selection_item(user) for user in users]
            log.info(
                "用户选择列表查询 userId=%s, pageNum=%s, pageSize=%s, returned=%s",
                security_utils.getUserId(),
                page.pageNum,
                pageSize,
                len(users),
            )
            return result
        finally:
            pagehelper.clearPage()

    # Web/移动端 MQTT 认证：JWT 签名合法还不够，必须回查登录态与用户状态
    def isValidWebSession(self, token: str | None) -> bool:  # noqa: N802
        try:
            claims = jwt.parse_token(token, self.secret)
            uuid = claims.get(constants.LOGIN_USER_KEY)
            if string_utils.isEmpty(uuid):
                return False
            loginUser = self.redisCache.getCacheObject(LOGIN_TOKEN_KEY + uuid)  # noqa: N806
            if loginUser is None or loginUser.user is None:
                return False
            user = loginUser.user
            return "0" == user.status and "2" != user.delFlag
        except Exception:  # noqa: BLE001
            return False

    def mqttAuth(  # noqa: N802  # mqtt认证
        self,
        callbackToken: str | None,  # @RequestHeader X-FastBee-Callback-Token
        clientid: str | None = None,
        username: str | None = None,
        password: str | None = None,
        peer: str | None = None,
    ) -> ResponseEntity:
        if (
            not self.mqttConfig.isTrustedCallback(callbackToken)
            or string_utils.isEmpty(clientid)
            or string_utils.isEmpty(username)
            or string_utils.isEmpty(password)
        ):
            return self._mqttAuthDenied()
        if clientid.startswith("server"):
            # 服务端认证：配置的账号密码认证
            if self.mqttConfig.matchesServerCredentials(username, password):
                log.info("-----------服务端mqtt认证成功,clientId:" + clientid + "---------------")
                return ResponseEntity("ok", OK)
            return self.toolService.returnUnauthorized(
                MqttAuthenticationModel(clientId=clientid, userName=username, password=password),
                "服务端 MQTT 凭据错误",
            )
        if clientid.startswith("web") or clientid.startswith("phone"):
            # web端和移动端认证：token有效且存在活跃登录态
            token = password
            if string_utils.isNotEmpty(token) and token.startswith(constants.TOKEN_PREFIX):
                token = token.replace(constants.TOKEN_PREFIX, "")
            if self.isValidWebSession(token):
                log.info("-----------移动端/Web端mqtt认证成功,clientId:" + clientid + "---------------")
                return ResponseEntity("ok", OK)
            return self.toolService.returnUnauthorized(
                MqttAuthenticationModel(clientId=clientid, userName=username, password=password),
                "移动端/Web端mqtt认证失败：登录态已失效或用户不可用",
            )
        try:
            return self.toolService.clientAuth(clientid, username, password, peer)
        except Exception as ex:  # noqa: BLE001
            # 旧版 Broker 按 HTTP 状态判断，不能落入会返回 HTTP 200 的全局异常处理。
            log.warning("MQTT 设备认证异常，类型=%s", _exception_type(ex))
            return self._mqttAuthDenied()

    def _mqttAuthDenied(self) -> ResponseEntity:
        return ResponseEntity("Unauthorized", UNAUTHORIZED)

    def mqttAuthv5(  # noqa: N802  # mqtt认证
        self, callbackToken: str | None, json=None
    ) -> ResponseEntity:
        if not self.mqttConfig.isTrustedCallback(callbackToken) or json is None:
            return self._mqttAuthv5Result(False)
        clientid = _get_string(json, "clientid")
        username = _get_string(json, "username")
        password = _get_string(json, "password")
        if string_utils.isEmpty(clientid) or string_utils.isEmpty(username) or string_utils.isEmpty(password):
            return self._mqttAuthv5Result(False)
        if clientid.startswith("server"):
            valid = self.mqttConfig.matchesServerCredentials(username, password)
            if valid:
                log.info("-----------服务端mqtt认证成功,clientId:" + clientid + "---------------")
            return self._mqttAuthv5Result(valid)
        if clientid.startswith("web") or clientid.startswith("phone"):
            # web端和移动端认证：token有效且存在活跃登录态
            token = password
            if string_utils.isNotEmpty(token) and token.startswith(constants.TOKEN_PREFIX):
                token = token.replace(constants.TOKEN_PREFIX, "")
            valid = self.isValidWebSession(token)
            if valid:
                log.info("-----------移动端/Web端mqtt认证成功,clientId:" + clientid + "---------------")
            return self._mqttAuthv5Result(valid)
        try:
            response = self.toolService.clientAuthv5(clientid, username, password, _get_string(json, "peerhost"))
            return response if response.status == OK else self._mqttAuthv5Result(False)
        except Exception as ex:  # noqa: BLE001
            log.warning("MQTT v5 设备认证异常，类型=%s", _exception_type(ex))
            return self._mqttAuthv5Result(False)

    def _mqttAuthv5Result(self, allowed: bool) -> ResponseEntity:
        result: dict = {}
        result["is_superuser"] = False
        result["result"] = "allow" if allowed else "deny"
        return ResponseEntity(result, OK)

    def webHookProcess(  # noqa: N802  # mqtt钩子处理
        self, webhookToken: str | None, model: MqttClientConnectModel | None
    ) -> ResponseEntity:
        if not self.mqttConfig.isTrustedWebhook(webhookToken):
            return ResponseEntity(None, UNAUTHORIZED)
        if model is not None:
            if model.action == "client_connected":
                self._handleDeviceWebhook(model.clientid, _WebhookEvent.CONNECTED, model.ipaddress, True)
            elif model.action == "client_disconnected":
                self._handleDeviceWebhook(model.clientid, _WebhookEvent.DISCONNECTED, None, True)
        return ResponseEntity(None, OK)

    def webHookProcessv5(  # noqa: N802  # mqtt钩子处理
        self, webhookToken: str | None, json=None
    ) -> ResponseEntity:
        if not self.mqttConfig.isTrustedWebhook(webhookToken):
            return ResponseEntity(None, UNAUTHORIZED)
        if json is not None:
            event = _get_string(json, "event")
            clientId = _get_string(json, "clientid")  # noqa: N806
            if event == "client.connected":
                self._handleDeviceWebhook(clientId, _WebhookEvent.CONNECTED, _get_string(json, "peername"), False)
            elif event == "client.disconnected":
                self._handleDeviceWebhook(clientId, _WebhookEvent.DISCONNECTED, None, False)
            elif event == "session.subscribed":
                self._handleDeviceWebhook(clientId, _WebhookEvent.SUBSCRIBED, None, False)
        return ResponseEntity(None, OK)

    def _handleDeviceWebhook(
        self, clientId: str | None, event, peerAddress: str | None, legacy: bool  # noqa: N803, A002
    ) -> None:
        try:
            device = self._findWebhookDevice(clientId, legacy)
            if device is None or DeviceStatus.FORBIDDEN.type == device.status:
                return
            if event is _WebhookEvent.SUBSCRIBED:
                self._publishWebhookShadow(device)
                return
            connected = event is _WebhookEvent.CONNECTED
            status = DeviceStatus.ONLINE.type if connected else DeviceStatus.OFFLINE.type
            device.status = status
            self.deviceService.updateDeviceStatusAndLocation(
                device, self._webhookDeviceIp(peerAddress) if connected else ""
            )
            self.messagePublish.publishStatus(
                device.productId,
                device.serialNumber,
                status,
                0 if device.isShadow is None else device.isShadow,
                0 if device.rssi is None else device.rssi,
            )
            if not connected:
                self.messagePublish.publishProperty(device.productId, device.serialNumber, None, 0)
                self.messagePublish.publishFunction(device.productId, device.serialNumber, None, 0)
            elif legacy:
                self._publishWebhookShadow(device)
        except Exception as ex:  # noqa: BLE001
            log.error("处理 MQTT 事件回调失败 event=%s, error=%s", event, _exception_type(ex))

    def _findWebhookDevice(self, clientId: str | None, legacy: bool) -> Device | None:  # noqa: N802
        if (
            string_utils.isBlank(clientId)
            or clientId.startswith("server")
            or clientId.startswith("web")
            or clientId.startswith("phone")
        ):
            return None
        fields = clientId.split("&")  # String.split("&", -1): trailing empties kept
        if len(fields) < 2 or string_utils.isBlank(fields[1]):
            return None
        productId = None  # noqa: N806
        if legacy or (len(fields) >= 4 and (fields[0] == "S" or fields[0] == "E")):
            if len(fields) < 4:
                return None
            try:
                productId = java_parse_long(fields[2])
                java_parse_long(fields[3])
            except JavaError:  # the NumberFormatException Long.parseLong raises
                return None
        device = self.deviceService.selectShortDeviceBySerialNumber(fields[1])
        return device if device is not None and (productId is None or productId == device.productId) else None

    def _webhookDeviceIp(self, peerAddress: str | None) -> str:  # noqa: N802
        if string_utils.isBlank(peerAddress):
            return ""
        try:
            host = HostAndPort.fromString(peerAddress.strip()).getHost()
            return host if InetAddresses_isInetAddress(host) else ""
        except ValueError:  # IllegalArgumentException
            return ""

    def _publishWebhookShadow(self, device: Device) -> None:  # noqa: N802
        if device.isShadow != 1:
            return
        shadow = self.deviceService.getDeviceShadowThingsModel(device)
        if shadow.properties:
            self.messagePublish.publishProperty(device.productId, device.serialNumber, shadow.properties, 3)
        if shadow.functions:
            self.messagePublish.publishFunction(device.productId, device.serialNumber, shadow.functions, 3)

    def ntp(self, deviceSendTime: int) -> dict:  # noqa: N802, A002  # 获取NTP时间
        ntpJson: dict = {}  # noqa: N806
        ntpJson["deviceSendTime"] = deviceSendTime
        ntpJson["serverRecvTime"] = _now_millis()
        ntpJson["serverSendTime"] = _now_millis()
        return ntpJson

    def uploadFile(self, file) -> AjaxResult:  # noqa: N802  # 文件上传
        try:
            filePath = RuoYiConfig.getProfile()  # noqa: N806
            # 文件名长度限制
            fileNamelength = len(file.getOriginalFilename())  # noqa: N806
            if fileNamelength > DEFAULT_FILE_NAME_LENGTH:
                raise FileNameLengthLimitExceededException(DEFAULT_FILE_NAME_LENGTH)
            # 获取文件名和文件类型
            fileName = file.getOriginalFilename()
            extension = file_upload_utils.getExtension(file)
            # 设置日期格式
            fileName = (
                "/iot/"
                + java_str(self.getLoginUser().userId)
                + "/"
                + date_utils.format_date("yyyy-MMdd-HHmmss", date_utils.getNowDate())
                + "."
                + java_str(extension)
            )
            # 创建目录
            desc = filePath + os.sep + fileName
            if not os.path.exists(desc):
                if not os.path.exists(os.path.dirname(desc)):
                    os.makedirs(os.path.dirname(desc))
            # 存储文件
            file.transferTo(desc)

            url = "/profile" + fileName
            ajax = AjaxResult.success()
            ajax.put("fileName", url)
            ajax.put("url", url)
            return ajax
        except Exception as e:  # noqa: BLE001
            return AjaxResult.error(_message_of(e))

    def download(  # noqa: N802  # 文件下载
        self, fileName: str | None, response: HttpServletResponse, request: HttpServletRequest  # noqa: N803, A002
    ) -> None:
        try:
            # if (!FileUtils.checkAllowDownload(fileName)) { throw ... }
            filePath = RuoYiConfig.getProfile()  # noqa: N806
            # 资源地址
            downloadPath = filePath + fileName.replace("/profile", "")
            # 下载名称
            downloadName = string_utils.substringAfterLast(downloadPath, "/")
            response.setContentType(file_utils.APPLICATION_OCTET_STREAM_VALUE)
            file_utils.setAttachmentResponseHeader(response, downloadName)
            file_utils.writeBytes(downloadPath, response.getOutputStream())
        except Exception as e:  # noqa: BLE001
            log.error("下载文件失败", exc_info=e)

    def genSdk(self, response: HttpServletResponse, deviceChip: int) -> None:  # noqa: N802, A002  # 生成SDK
        data = self.downloadCode(deviceChip)
        self._genSdk(response, data)

    # 生成zip文件
    def _genSdk(self, response: HttpServletResponse, data: bytes) -> None:
        response.reset()
        response.addHeader("Access-Control-Allow-Origin", "*")
        response.addHeader("Access-Control-Expose-Headers", "Content-Disposition")
        response.setHeader("Content-Disposition", 'attachment; filename="fastbee.zip"')
        response.addHeader("Content-Length", "" + str(len(data)))
        response.setContentType("application/octet-stream; charset=UTF-8")
        response.getOutputStream().write(data)

    # 批量生成代码（下载方式）
    def downloadCode(self, deviceChip: int) -> bytes:  # noqa: N802, A002
        import io
        import zipfile

        outputStream = io.BytesIO()
        # ZipOutputStream(zip) with generatorCode(deviceChip, zip) commented out: the zip stays empty
        zip = zipfile.ZipFile(outputStream, "w", zipfile.ZIP_DEFLATED)
        zip.close()  # IOUtils.closeQuietly(zip)
        return outputStream.getvalue()

    def getTopics(self, isSimulate: bool | None) -> AjaxResult:  # noqa: N802, A002  # 获取所有下发的topic
        return AjaxResult.success(_topics_utils_get_all_get(isSimulate))

    def decode(self, bo: DeCodeBo) -> AjaxResult:  # 指令编码
        # AjaxResult.success(text): the String overload Java picks for a String-typed argument,
        # so the decoded text (or a null) is the msg, never the data
        text = self.deCodeService.protocolDeCode(bo)
        if isinstance(text, str):
            return AjaxResult.success(text)
        return AjaxResult(200, text, None)  # success((String) null): the msg is null


# ---------------------------------------------------------------- helpers


class _WebhookEvent:
    """the private enum WebhookEvent { CONNECTED, DISCONNECTED, SUBSCRIBED }."""

    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    SUBSCRIBED = "SUBSCRIBED"


def _selection_item(user) -> UserSelectionItem:
    """new UserSelectionItem(user): the four fields, the phone masked."""
    item = UserSelectionItem()
    item.userId = user.userId
    item.userName = user.userName
    item.nickName = user.nickName
    item.phonenumber = _mask_phone(user.phonenumber)
    item.createTime = user.createTime
    return item


def _mask_phone(phone: str | None) -> str | None:
    """UserSelectionItem.maskPhone."""
    if string_utils.isEmpty(phone):
        return phone
    import re

    return (
        string_utils.hide(phone, 3, 7)
        if re.fullmatch(r"[0-9]{11}", phone)
        else string_utils.hide(phone, 0, len(phone))
    )


def _topics_utils_get_all_get(isSimulate: bool | None):  # noqa: N802
    """TopicsUtils.getAllGet(boolean): the type-4 topics.  The PROPERTY_GET branch is dead —
    PROPERTY_GET is type 1 and never enters the loop — so a true isSimulate removes nothing and
    an absent one is a NullPointerException at the unbox."""
    from fastbee.app.common.enums.topic_type import TopicType
    from fastbee.app.common.utils.gateway.mq.topics import Topics

    result: list[Topics] = []
    for name in TopicType.__constants__:
        topic_type = TopicType(name)
        if topic_type.type == 4:
            topics = Topics()
            topics.topicName = topic_type.topicSuffix
            topics.desc = topic_type.msg
            topics.qos = 1
            result.append(topics)
            if _unbox(isSimulate) and topic_type == TopicType.PROPERTY_GET:
                result.remove(topics)
    return result


def _unbox(value):
    if value is None:
        raise NullPointerException(None)
    return value


def _get_string(jsonObject, key: str) -> str | None:
    from fastbee.fastjson import get_string

    return get_string(jsonObject, key)


def _exception_type(ex: BaseException) -> str:
    """ex.getClass().getSimpleName() of the exception the port raised."""
    java_class = getattr(ex, "java_class", None)
    return (java_class or type(ex).__name__).rpartition(".")[-1]


def _message_of(e: BaseException) -> str | None:
    """e.getMessage() inside the upload's catch (Exception e)."""
    from fastbee.web.errors import get_message

    return get_message(e)


def _get_order_by(page) -> str:
    """PageDomain.getOrderBy(), after buildPageRequest ran setIsAsc."""
    if string_utils.isEmpty(page.orderByColumn):
        return ""
    is_asc = page.isAsc
    if string_utils.isEmpty(is_asc):  # setIsAsc leaves the field default "asc"
        is_asc = "asc"
    elif is_asc == "ascending":
        is_asc = "asc"
    elif is_asc == "descending":
        is_asc = "desc"
    return to_under_score_case(page.orderByColumn) + " " + is_asc


def _escape_order_by_sql(value: str | None) -> str | None:
    """SqlUtil.escapeOrderBySql."""
    import re

    if string_utils.isNotEmpty(value) and not re.fullmatch(r"[a-zA-Z0-9_ ,.]+", value):
        raise SqlUtilError("参数不符合规范，不能进行查询")
    if len(value or "") > 500:
        raise SqlUtilError("参数已超过最大限制，不能进行查询")
    return value


def _now_millis() -> int:
    import time

    return time.time_ns() // 1_000_000
