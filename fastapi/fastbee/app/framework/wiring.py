"""The framework's beans that need the configuration: built once at start and registered in the
container, as Spring injects them into the framework's services.  ``server.py`` calls ``wire``;
a package with configured beans of its own offers the same function."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant.constants import LOGOUT
from fastbee.app.framework.config.captcha_config import getKaptchaBean, getKaptchaBeanMath
from fastbee.app.framework.manager.async_manager import me
from fastbee.app.framework.manager.factory.async_factory import AsyncFactory
from fastbee.app.framework.web.service.sys_password_service import SysPasswordService
from fastbee.app.framework.web.service.token_service import TokenService
from fastbee.settings import Settings
from fastbee.web import container
from fastbee.web.i18n import message, system_locale


def wire(settings: Settings, cache: Any) -> TokenService:
    """Register the captcha producers, the password service and the token service; return the
    last, which the request pipeline reads the session through."""
    container.register("captchaProducer", getKaptchaBean())
    container.register("captchaProducerMath", getKaptchaBeanMath())
    policy = settings.get("user.password", {})
    container.register(
        "com.fastbee.framework.web.service.SysPasswordService",
        SysPasswordService(
            cache,
            int(policy.get("maxRetryCount", 5)),
            int(policy.get("lockTime", 10)),
            recordLogininfor=recordLogininfor,
        ),
    )
    return container.register(
        "com.fastbee.framework.web.service.TokenService",
        TokenService(
            cache,
            settings.get("token.header", "Authorization"),
            settings.get("token.secret"),
            int(settings.get("token.expireTime", 30)),
            userDetailsService=_optional("com.fastbee.framework.web.service.UserDetailsServiceImpl"),
            sysClientService=_optional("com.fastbee.system.service.ISysClientService"),
        ),
    )


def recordLogininfor(username: str | None, status: str, text: str | None) -> None:
    """AsyncManager.me().execute(AsyncFactory.recordLogininfor(username, status, text))."""
    me().execute(AsyncFactory.recordLogininfor(username, status, text))


def recordLogout(username: str | None) -> None:
    """LogoutSuccessHandlerImpl queues the login log row before it answers."""
    recordLogininfor(username, LOGOUT, message("user.logout.success", locale=system_locale()))


def _optional(fqcn: str) -> Any:
    """A collaborator a later phase ports; None until then."""
    try:
        return container.bean(fqcn)
    except (ImportError, AttributeError, KeyError):
        return None
