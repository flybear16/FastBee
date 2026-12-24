"""com.fastbee.mqtt.auth.AuthService (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/auth/AuthService.java):
客户端认证 — the server, web/phone and device classes, the web one re-checking the live Redis
login on every use."""

from __future__ import annotations

import logging

from fastbee.app.common.constant.cache_constants import LOGIN_TOKEN_KEY
from fastbee.app.common.constant.constants import LOGIN_USER_KEY, TOKEN_PREFIX
from fastbee.app.common.utils.string_utils import isEmpty, isNotEmpty
from fastbee.settings import settings
from fastbee.web import container

log = logging.getLogger("fastbee.AuthService")

OK = 200  # org.springframework.http.HttpStatus.OK


class AuthService:

    def __init__(self) -> None:
        self.toolService = container.bean("com.fastbee.iot.service.IToolService")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.mqttConfig = container.bean("com.fastbee.mqttclient.MqttClientConfig")  # noqa: N815
        self.userService = container.bean("com.fastbee.system.service.ISysUserService")
        # 令牌秘钥 @Value("${token.secret}")
        self.secret = settings.get("token.secret")

    # /** MQTT客户端认证 */
    def authenticate(self, clientId: str, username: str, password: str) -> "MqttClientPrincipal | None":  # noqa: N802, N803
        return self.authenticateWithPeer(clientId, username, password, None)

    def authenticateWithPeer(self, clientId: str, username: str, password: str, peer: str | None):  # noqa: N802, N803
        """authenticate(clientId, username, password, peer)."""
        if isEmpty(clientId) or isEmpty(username) or isEmpty(password):
            log.error("=>客户端参数缺少,clientId:%s", clientId)
            return None
        try:
            if clientId.startswith("server"):
                # 服务端认证：配置的账号密码认证
                if self.mqttConfig.matchesServerCredentials(username, password):
                    log.info("-----------服务端mqtt认证成功,clientId:" + clientId + "---------------")
                    return self._of(clientId, "SERVER")
                response = self.toolService.returnUnauthorized(
                    _auth_model(clientId, username, password),
                    "mqtt账号和密码与认证服务器配置不匹配",
                )
                log.warn("=>服务端认证失败[%s]", response.body)
                from fastbee.web.errors import ServiceException

                raise ServiceException("服务端认证失败:" + _body_text(response))
            if clientId.startswith("web") or clientId.startswith("phone"):
                return self.authenticateWebClient(clientId, username, password)
            # 设备端认证
            response = self.toolService.clientAuth(clientId, username, password, peer)
            if response.status == OK:  # getStatusCodeValue() == HttpStatus.OK.value()
                return self._of(clientId, "DEVICE")
            log.warn("=>设备端认证失败")
            from fastbee.web.errors import ServiceException

            raise ServiceException("设备端认证失败:" + _body_text(response))
        except Exception as e:  # noqa: BLE001
            log.error("=>客户端认证失败", exc_info=e)
            return None

    # /** Web / 移动端认证：校验 JWT 并解析出平台用户身份 */
    def authenticateWebClient(self, clientId: str, username: str, password: str):  # noqa: N802, N803
        from fastbee.security import jwt as jwt_mod
        from fastbee.web.errors import ServiceException

        token = password
        if isNotEmpty(token) and token.startswith(TOKEN_PREFIX):
            token = token.replace(TOKEN_PREFIX, "")
        try:
            # Jwts.parser().setSigningKey(secret).parseClaimsJws(token).getBody()
            claims = jwt_mod.parse_token(token, self.secret)
        except Exception:  # noqa: BLE001 -- the JwtException JJWT raises
            response = self.toolService.returnUnauthorized(
                _auth_model(clientId, username, password), "登录令牌无效"
            )
            log.warn("=>移动端/Web端mqtt认证失败[%s]", response.body)
            raise ServiceException("移动端/Web端mqtt认证失败:" + _body_text(response)) from None
        # 回查登录态：令牌签名合法但已注销/已过期时必须拒绝
        uuid = claims.get(LOGIN_USER_KEY)
        if isEmpty(uuid):
            log.warn("=>移动端/Web端mqtt认证失败[令牌中缺少登录标识]")
            raise ServiceException("移动端/Web端mqtt认证失败:令牌中缺少登录标识")
        loginUser = self.redisCache.getCacheObject(LOGIN_TOKEN_KEY + uuid)
        if loginUser is None or loginUser.user is None:
            log.warn("=>移动端/Web端mqtt认证失败[登录态已失效],clientId:%s", clientId)
            raise ServiceException("移动端/Web端mqtt认证失败:登录态已失效，请重新登录")
        principal = self._of_web(clientId, loginUser.user.userId, False)
        principal.sessionId = uuid
        user = self.currentWebUser(principal)
        if user is None:
            raise ServiceException("登录态不可用或必须先修改默认密码")
        log.info(
            "-----------移动端/Web端mqtt认证成功,clientId:%s,userId:%s---------------",
            clientId,
            user.userId,
        )
        principal.admin = user.admin
        return principal

    # /** Check every Web operation/delivery; a valid old TCP connection is not a valid login session. */
    def currentWebUser(self, principal):  # noqa: N802
        if principal is None or not principal.web or isEmpty(principal.sessionId):
            return None
        from fastbee.app.common.utils.password_policy import requiresChange

        login = self.redisCache.getCacheObject(LOGIN_TOKEN_KEY + principal.sessionId)
        if (
            login is None
            or login.user is None
            or not _objects_equals(principal.userId, login.user.userId)
            or "0" != login.user.status
            or "2" == login.user.delFlag
            or requiresChange(login)
        ):
            return None
        current = self.userService.selectUserById(principal.userId)
        if (
            current is None
            or "0" != current.status
            or "2" == current.delFlag
            or not _objects_equals(current.password, login.user.password)
        ):
            return None
        return current

    # MqttClientPrincipal.of(clientId, clientType) — the generated bean carries the fields only
    @staticmethod
    def _of(clientId: str, clientType: str):
        from fastbee.app.common.core.domain.model.mqtt_client_principal import ClientType, MqttClientPrincipal

        principal = MqttClientPrincipal()
        principal.clientId = clientId
        principal.clientType = getattr(ClientType, clientType)
        return principal

    # MqttClientPrincipal.ofWeb(clientId, userId, admin)
    @staticmethod
    def _of_web(clientId: str, userId: int, admin: bool):
        from fastbee.app.common.core.domain.model.mqtt_client_principal import ClientType, MqttClientPrincipal

        principal = MqttClientPrincipal()
        principal.clientId = clientId
        principal.clientType = ClientType.WEB
        principal.userId = userId
        principal.admin = admin
        return principal


def _auth_model(clientId: str, username: str, password: str):
    from fastbee.app.iot.model.mqtt_authentication_model import MqttAuthenticationModel

    return MqttAuthenticationModel(
        clientId=clientId, userName=username, password=password
    )


def _body_text(response) -> str:
    """response.getBody(): the body the dispatcher would write; the auth callback returns text."""
    body = response.body
    return body if isinstance(body, str) else str(body)


def _objects_equals(left, right) -> bool:
    """java.util.Objects.equals(Long, Long) / (String, String)."""
    return left == right if (left is None or right is None) else left == right


from typing import TYPE_CHECKING  # noqa: E402

if TYPE_CHECKING:
    from fastbee.app.common.core.domain.model.mqtt_client_principal import MqttClientPrincipal
