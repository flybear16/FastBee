"""com.fastbee.framework.web.service.TokenService (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/TokenService.java).

The JWT carries only the session key; the session itself is the LoginUser stored in Redis under
login_tokens:<uuid> (and login_userId:<id>), through the fastjson2 codec in fastbee.fastjson.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from fastbee.app.common.constant.cache_constants import LOGIN_TOKEN_KEY, LOGIN_USERID_KEY
from fastbee.app.common.constant.constants import JWT_USERNAME, LOGIN_USER_KEY, TOKEN_PREFIX
from fastbee.app.common.core.redis.redis_cache import MINUTES, RedisCache
from fastbee.app.common.utils import password_policy, string_utils
from fastbee.app.common.utils.ip import address_utils, ip_utils
from fastbee.security import jwt
from fastbee.web import context
from fastbee.web.errors import JavaError
from fastbee.web.jackson import HashMap
from fastbee.web.text import java_str, java_substring

log = logging.getLogger("fastbee.token")

MILLIS_SECOND = 1000
MILLIS_MINUTE = 60 * MILLIS_SECOND
MILLIS_MINUTE_TWENTY = 20 * 60 * 1000


def currentTimeMillis() -> int:
    return time.time_ns() // 1_000_000


def fastUUID() -> str:
    """IdUtils.fastUUID(): Hutool's UUID.fastUUID().toString(), a random UUID in lower case with dashes."""
    return str(uuid.uuid4())


def _message(error: BaseException) -> str:
    """e.getMessage(): the text of a JwtError or JavaError, null for the other exceptions."""
    return java_str(getattr(error, "message", None))


class TokenService:
    def __init__(
        self,
        redisCache: RedisCache,
        header: str,
        secret: str,
        expireTime: int,
        userDetailsService: Any = None,
        sysClientService: Any = None,
    ):
        self.redisCache = redisCache
        self.header = header
        self.secret = secret
        self.expireTime = expireTime
        self.userDetailsServiceImpl = userDetailsService
        self.sysClientService = sysClientService

    def getLoginUser(self, request) -> Any:
        token = self.getToken(request)
        if string_utils.isNotEmpty(token):
            try:
                claims = self.parseToken(token)
                userKey = self.getTokenKey(self._claim(claims))
                user = self.redisCache.getCacheObject(userKey)
                user.requestToken = token
                return user
            except Exception as error:
                log.info("获取缓存报错：%s", _message(error))
        return None

    def getLoginUserByToken(self, token: str | None) -> Any:
        if string_utils.isNotEmpty(token):
            try:
                claims = self.parseToken(token)
                return self.redisCache.getCacheObject(self.getTokenKey(self._claim(claims)))
            except Exception as error:
                log.info("获取缓存报错：%s", _message(error))
        return None

    def getLoginUserByUserId(self, userId: int | None) -> Any:
        if userId is not None:
            try:
                return self.redisCache.getCacheObject(self.getUserIdKey(userId))
            except Exception as error:
                log.info("获取缓存报错：%s", _message(error))
        return None

    def setLoginUser(self, loginUser) -> None:
        if loginUser is not None and string_utils.isNotEmpty(loginUser.token):
            self.refreshToken(loginUser)

    def delLoginUser(self, token: str | None) -> None:
        if string_utils.isNotEmpty(token):
            self.redisCache.deleteObject(self.getTokenKey(token))

    def createToken(self, loginUser, secret: str | None = None, expireTime: int | None = None) -> str:
        """createToken(loginUser) for the web session; with secret and expireTime, the session of a SysClient."""
        password_policy.requiresChange(loginUser)
        token = fastUUID()
        loginUser.token = token
        self.setUserAgent(loginUser)
        if secret is None and expireTime is None:
            self.refreshToken(loginUser)
            claims = HashMap()
            claims[LOGIN_USER_KEY] = token
            claims[JWT_USERNAME] = loginUser.username
        else:
            self.refreshToken(loginUser, expireTime)
            claims = HashMap()
            claims[LOGIN_USER_KEY] = token
        return jwt.create_token(claims, self.secret if secret is None else secret)

    def addToken(self, user, sysClient) -> int:
        loginUser = self.userDetailsServiceImpl.createLoginUser(user)
        sysClient.token = TOKEN_PREFIX + self.createToken(
            loginUser, sysClient.clientSecret, self._intExact(sysClient.timeout)
        )
        return self.sysClientService.insertSysClient(sysClient)

    def updateToken(self, loginuser, sysClient) -> int:
        claims = self._parseClientToken(sysClient)
        if claims is None:
            user = self.userDetailsServiceImpl.createLoginUser(loginuser)
            sysClient.token = TOKEN_PREFIX + self.createToken(
                user, sysClient.clientSecret, self._intExact(sysClient.timeout)
            )
        else:
            uuid_ = self._claim(claims)
            user = self.redisCache.getCacheObject(self.getTokenKey(uuid_))
            if user is None:
                user = self.userDetailsServiceImpl.createLoginUser(loginuser)
            log.debug("loginUser:%s", user)
            if sysClient.enable is not None and "1" == sysClient.enable:
                self.delLoginUser(uuid_)
                sysClient.token = TOKEN_PREFIX + self.createToken(
                    user, sysClient.clientSecret, self._intExact(sysClient.timeout)
                )
            elif "0" == sysClient.enable:
                self.delLoginUser(uuid_)
        return self.sysClientService.updateSysClient(sysClient)

    def verifyToken(self, loginUser) -> None:
        expireTime = loginUser.expireTime
        currentTime = currentTimeMillis()
        if expireTime - currentTime <= MILLIS_MINUTE_TWENTY:
            self.refreshToken(loginUser)

    def refreshToken(self, loginUser, expireTime: int | None = None) -> None:
        """refreshToken(loginUser, expireTime) stores for that many minutes; refreshToken(loginUser)
        uses token.expireTime and keeps a never-expiring session without a TTL."""
        mine = expireTime is None
        if mine:
            expireTime = self.expireTime
        loginUser.loginTime = currentTimeMillis()
        loginUser.expireTime = loginUser.loginTime + expireTime * MILLIS_MINUTE
        userKey = self.getTokenKey(loginUser.token)
        if mine:
            userIdKey = self.getUserIdKey(loginUser.userId)
            if loginUser.neverExpire is True:
                self.redisCache.setCacheObject(userKey, loginUser)
                self.redisCache.setCacheObject(userIdKey, loginUser)
            else:
                self.redisCache.setCacheObject(userKey, loginUser, expireTime, MINUTES)
                self.redisCache.setCacheObject(userIdKey, loginUser, expireTime, MINUTES)
        else:
            self.redisCache.setCacheObject(userKey, loginUser, expireTime, MINUTES)

    def setUserAgent(self, loginUser) -> None:
        from fastbee import useragent  # eu.bitwalker.useragentutils.UserAgent, ported in this package

        request = context.require().request
        userAgent = useragent.parse_user_agent_string(request.headers.get("User-Agent"))
        ip = ip_utils.getIpAddr(request)
        loginUser.ipaddr = ip
        loginUser.loginLocation = address_utils.getRealAddressByIP(ip)
        loginUser.browser = userAgent.browser.name
        loginUser.os = userAgent.operatingSystem.name

    def _createToken(self, claims: dict, secret: str | None = None) -> str:
        return jwt.create_token(claims, self.secret if secret is None else secret)

    def parseToken(self, token: str) -> dict:
        return jwt.parse_token(token, self.secret)

    def _parseClientToken(self, sysClient) -> dict | None:
        if sysClient.clientSecret is not None and sysClient.token != "":
            return jwt.parse_token(java_substring(sysClient.token, len(TOKEN_PREFIX)), sysClient.clientSecret)
        return None

    def getUsernameFromToken(self, token: str) -> str | None:
        claims = self.parseToken(token)
        return java_str(claims.get(JWT_USERNAME))  # DefaultClaims.getSubject(): getString, null stays null

    def getToken(self, request) -> str | None:
        token = request.headers.get(self.header)
        if string_utils.isEmpty(token):
            uri = request.scope.get("raw_path", b"").decode("latin-1")
            if "/v2/api-docs" in uri or "/v3/api-docs" in uri:
                token = request.cookies.get("Admin-Token")
        if string_utils.isNotEmpty(token) and token.startswith(TOKEN_PREFIX):
            token = token.replace(TOKEN_PREFIX, "")
        return token

    def getTokenKey(self, uuid: str | None) -> str:
        return LOGIN_TOKEN_KEY + (uuid if uuid is not None else "null")

    def getUserIdKey(self, userId: int | None) -> str:
        return LOGIN_USERID_KEY + java_str(userId)

    @staticmethod
    def _claim(claims: dict) -> str:
        """(String) claims.get(LOGIN_USER_KEY): a missing or non-string claim is a ClassCastException."""
        value = claims.get(LOGIN_USER_KEY)
        if not isinstance(value, str):
            raise JavaError(None)
        return value

    @staticmethod
    def _intExact(value: int) -> int:
        """Math.toIntExact(Long): ArithmeticException "integer overflow" outside the int range."""
        if not -(2**31) <= value < 2**31:
            raise JavaError("integer overflow")
        return value
