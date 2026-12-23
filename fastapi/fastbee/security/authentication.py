"""org.springframework.security.authentication.UsernamePasswordAuthenticationToken (the base class
AbstractAuthenticationToken) and com.fastbee.framework.security.context.AuthenticationContextHolder.

SysLoginService builds the token from the submitted username and password, parks it in the
context holder, and SysPasswordService reads it back while the password is checked.
"""

from __future__ import annotations

from typing import Any

from fastbee.web import context
from fastbee.web.text import java_str


class UsernamePasswordAuthenticationToken:
    def __init__(self, principal: Any, credentials: Any = None):
        self.principal = principal
        self.credentials = credentials
        self.authenticated = False  # the two-argument constructor leaves the token unauthenticated

    def getPrincipal(self) -> Any:
        return self.principal

    def getCredentials(self) -> Any:
        return self.credentials

    def getName(self) -> str:
        """AbstractAuthenticationToken.getName(): a plain principal is printed, a null one is ""."""
        return (
            ""
            if self.principal is None
            else self.principal
            if isinstance(self.principal, str)
            else java_str(self.principal)
        )

    def isAuthenticated(self) -> bool:
        return self.authenticated


class AuthenticationContextHolder:
    @staticmethod
    def getContext() -> Any:
        return context.require().auth_context

    @staticmethod
    def setContext(object: Any) -> None:
        context.require().auth_context = object

    @staticmethod
    def clearContext() -> None:
        ctx = context.current()
        if ctx is not None:
            ctx.auth_context = None
