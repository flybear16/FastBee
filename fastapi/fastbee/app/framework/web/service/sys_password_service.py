"""com.fastbee.framework.web.service.SysPasswordService (springboot/fastbee-framework/src/main/java/com/fastbee/framework/web/service/SysPasswordService.java).

After user.password.maxRetryCount wrong passwords the account stays locked for user.password.lockTime
minutes; the count is the Redis value pwd_err_cnt:<username>.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastbee.app.common.constant.cache_constants import PWD_ERR_CNT_KEY
from fastbee.app.common.constant.constants import LOGIN_FAIL
from fastbee.app.common.core.redis.redis_cache import MINUTES, RedisCache
from fastbee.app.common.utils import security_utils
from fastbee.security.authentication import AuthenticationContextHolder
from fastbee.web.errors import UserPasswordNotMatchException, UserPasswordRetryLimitExceedException
from fastbee.web.i18n import message
from fastbee.web.text import java_str


class SysPasswordService:
    def __init__(
        self,
        redisCache: RedisCache,
        maxRetryCount: int,
        lockTime: int,
        recordLogininfor: Callable[[str, str, str], None] | None = None,
    ):
        """recordLogininfor stands for AsyncManager.me().execute(AsyncFactory.recordLogininfor(username, status, message))."""
        self.redisCache = redisCache
        self.maxRetryCount = maxRetryCount
        self.lockTime = lockTime
        self.recordLogininfor = recordLogininfor

    def getCacheKey(self, username: str) -> str:
        return PWD_ERR_CNT_KEY + username

    def validate(self, user: Any) -> None:
        token = AuthenticationContextHolder.getContext()
        username = token.getName()
        password = java_str(token.getCredentials())
        retryCount = self.redisCache.getCacheObject(self.getCacheKey(username))
        if retryCount is None:
            retryCount = 0
        if retryCount >= self.maxRetryCount:
            self._record(
                username, message("user.password.retry.limit.exceed", self.maxRetryCount, self.lockTime)
            )
            raise UserPasswordRetryLimitExceedException(self.maxRetryCount, self.lockTime)
        if not self.matches(user, password):
            retryCount = retryCount + 1
            self._record(username, message("user.password.retry.limit.count", retryCount))
            self.redisCache.setCacheObject(self.getCacheKey(username), retryCount, self.lockTime, MINUTES)
            raise UserPasswordNotMatchException()
        self.clearLoginRecordCache(username)

    def socialValidate(self, user: Any, encodePwd: str) -> None:
        username = user.userName
        password = user.password
        retryCount = self.redisCache.getCacheObject(self.getCacheKey(username))
        if retryCount is None:
            retryCount = 0
        if retryCount >= self.maxRetryCount:
            self._record(
                username, message("user.password.retry.limit.exceed", self.maxRetryCount, self.lockTime)
            )
            raise UserPasswordRetryLimitExceedException(self.maxRetryCount, self.lockTime)
        if password != encodePwd:
            retryCount = retryCount + 1
            self._record(username, message("user.password.retry.limit.count", retryCount))
            self.redisCache.setCacheObject(self.getCacheKey(username), retryCount, self.lockTime, MINUTES)
            raise UserPasswordNotMatchException()
        self.clearLoginRecordCache(username)

    def matches(self, user: Any, rawPassword: str | None) -> bool:
        return security_utils.matchesPassword(rawPassword, user.password)

    def clearLoginRecordCache(self, loginName: str) -> None:
        if self.redisCache.hasKey(self.getCacheKey(loginName)):
            self.redisCache.deleteObject(self.getCacheKey(loginName))

    def _record(self, username: str, text: str) -> None:
        if self.recordLogininfor is not None:
            self.recordLogininfor(username, LOGIN_FAIL, text)
