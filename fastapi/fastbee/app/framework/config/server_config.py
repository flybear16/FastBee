"""com.fastbee.framework.config.ServerConfig (springboot/fastbee-framework/src/main/java/com/fastbee/framework/config/ServerConfig.java):
the address a request came to, scheme, host, port and context path."""

from __future__ import annotations

from fastbee.web.context import require


class ServerConfig:
    def getUrl(self) -> str:  # noqa: N802
        """获取完整的请求路径，包括：域名，端口，上下文访问路径"""
        return self.getDomain(require().request)

    @staticmethod
    def getDomain(request) -> str:  # noqa: N802
        """getRequestURL() without the request URI, then the context path."""
        url = str(request.getRequestURL())
        return url[: len(url) - len(request.getRequestURI())] + request.getServletContext().getContextPath()
