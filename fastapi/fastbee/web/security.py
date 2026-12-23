"""Spring Security's chain for FastBee, as it runs in SecurityConfig.java and ResourcesConfig.java.

Measured on the Java oracle with raw requests (tests/test_dispatch.py):

- HeaderWriterFilter puts ``Vary: Origin``, ``Vary: Access-Control-Request-Method`` and ``Vary:
  Access-Control-Request-Headers`` on every response that enters the chain, and the three
  X-headers on it when it is committed (no Cache-Control: cacheControl is disabled).
- CORS is open to every origin with credentials.  A preflight (OPTIONS with an Origin and an
  Access-Control-Request-Method) is answered 200 with an empty body, without reaching MVC: a
  cross-origin one gets the origin echoed, the requested method, the requested headers and a max
  age of 1800; a same-origin one gets nothing more.  Any other cross-origin request gets the
  origin echoed and ``access-control-allow-credentials: true``.  A preflight whose request target
  Spring Security's firewall rejects is answered 403 ``Invalid CORS request`` with only the Vary
  headers.
- LogoutFilter logs out a GET, POST, PUT or DELETE to exactly ``/logout`` (LogoutConfigurer's four
  request matchers), before the token is looked at; other methods fall through to MVC's 404.
- JwtAuthenticationTokenFilter loads the session; a user who still has the factory password is
  let through to the paths PasswordPolicy allows and answered 403 elsewhere.
- Authorization goes through the permitAll patterns in SecurityConfig's order, on the decoded
  path; anything else needs a session, and a request without one gets the 401 body at HTTP 200.
"""

from __future__ import annotations

import re

from fastbee.app.common.utils.password_policy import allowedWhileChanging, requiresChange
from fastbee.web.jackson import AjaxResult, dumps
from fastbee.web.router import ant_match

VARY = (
    ("Vary", "Origin"),
    ("Vary", "Access-Control-Request-Method"),
    ("Vary", "Access-Control-Request-Headers"),
)
X_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-XSS-Protection", "1; mode=block"),
    ("X-Frame-Options", "SAMEORIGIN"),
)
SECURITY_HEADERS = VARY + X_HEADERS

# SecurityConfig.java:113-130, in order; None means any method.
PERMIT_ALL: tuple[tuple[tuple[str, ...] | None, str], ...] = (
    (None, "/login"),
    (None, "/register"),
    (None, "/captchaImage"),
    (None, "/iot/tool/register"),
    (None, "/iot/tool/ntp"),
    (None, "/iot/tool/download"),
    (None, "/auth/**/**"),
    (None, "/wechat/mobileLogin"),
    (None, "/wechat/miniLogin"),
    (None, "/wechat/wxBind/callback"),
    (("POST",), "/iot/tool/mqtt/auth"),
    (("POST",), "/iot/tool/mqtt/authv5"),
    (("POST",), "/iot/tool/mqtt/webhook"),
    (("POST",), "/iot/tool/mqtt/webhookv5"),
    (None, "/zlmhook/**"),
    (None, "/goview/sys/login"),
    (None, "/goview/project/getData"),
    (None, "/app/language/list"),
    (("GET",), "/"),
    (("GET",), "/*.html"),
    (("GET",), "/**/*.html"),
    (("GET",), "/**/*.css"),
    (("GET",), "/**/*.js"),
    (("GET",), "/profile/**"),
    (None, "/swagger-ui.html"),
    (None, "/swagger-resources/**"),
    (None, "/webjars/**"),
    (None, "/druid/**"),
)
CORS_MAX_AGE = "1800"


class InvalidOrigin(Exception):
    """UriComponentsBuilder.fromOriginHeader threw: the chain stops with Boot's 500 page."""


def anonymous_patterns(endpoints) -> tuple[tuple[None, str], ...]:
    """PermitAllUrlProperties: the patterns of @Anonymous handlers, their {variables} as *."""
    return tuple(
        (None, re.sub(r"\{.*?\}", "*", pattern))
        for endpoint in endpoints
        if endpoint.permit_all
        for pattern in endpoint.paths
    )


def permit_all(method: str, lookup: str, anonymous: tuple = ()) -> bool:
    """FilterSecurityInterceptor's decision: does a permitAll rule match the request?"""
    for methods, pattern in (*anonymous, *PERMIT_ALL):
        if (methods is None or method in methods) and ant_match(pattern, lookup):
            return True
    return False


def parse_origin(origin: str) -> tuple[str | None, str, int]:
    """UriComponentsBuilder.fromOriginHeader: (scheme, host, port), the port -1 when absent."""
    scheme, separator, rest = origin.partition("://")
    if not separator:
        return None, origin, -1
    authority = re.split(r"[/?#]", rest, maxsplit=1)[0].rpartition("@")[2]
    if authority.startswith("["):  # an IPv6 literal
        end = authority.find("]")
        if end == -1 or not re.fullmatch(r"[0-9A-Fa-f:.]+", authority[1:end]):
            raise InvalidOrigin(origin)
        host, port = authority[: end + 1], authority[end + 1 :]
    else:
        host, _, port = authority.partition(":")
        if not re.fullmatch(r"[A-Za-z0-9.\-_]+", host):
            raise InvalidOrigin(origin)
    if port.startswith(":"):
        port = port[1:]
    if port and not port.isdigit():
        raise InvalidOrigin(port)
    return scheme, host, int(port) if port else -1


def is_same_origin(origin: str, host_header: str | None, port: int) -> bool:
    """UrlUtils.isSameOrigin against the request's scheme (http), server name and port."""
    scheme, host, origin_port = parse_origin(origin)
    server_name = host_name(host_header or "")
    server_port = host_port(host_header, port)
    return (
        scheme == "http"
        and server_name == host
        and _effective(server_port, "http") == _effective(origin_port, scheme)
    )


def is_cors_request(origin: str | None, host_header: str | None, port: int) -> bool:
    """CorsUtils.isCorsRequest: an Origin header that is not this server's own scheme, host and port."""
    return origin is not None and not is_same_origin(origin, host_header, port)


def is_preflight(method: str, origin: str | None, request_method: str | None) -> bool:
    """CorsUtils.isPreFlightRequest: OPTIONS with an Origin and an Access-Control-Request-Method."""
    return method == "OPTIONS" and origin is not None and request_method is not None


def preflight_headers(
    origin: str, same_origin: bool, request_method: str | None, request_headers: list[str]
) -> tuple[tuple[str, str], ...]:
    """DefaultCorsProcessor's response headers for an accepted preflight."""
    if same_origin:
        return ()
    out = [("Access-Control-Allow-Origin", origin)]
    if request_method is not None:
        out.append(("Access-Control-Allow-Methods", request_method))
    if request_headers:
        out.append(("Access-Control-Allow-Headers", ", ".join(request_headers)))
    return (*out, ("Access-Control-Allow-Credentials", "true"), ("Access-Control-Max-Age", CORS_MAX_AGE))


def cors_headers(origin: str) -> tuple[tuple[str, str], ...]:
    """DefaultCorsProcessor's response headers for a cross-origin request that is not a preflight."""
    return (("Access-Control-Allow-Origin", origin), ("Access-Control-Allow-Credentials", "true"))


def unauthorized(request_uri: str) -> tuple[int, tuple[tuple[str, str], ...], bytes]:
    """AuthenticationEntryPointImpl through ServletUtils.renderString."""
    return render(dumps(AjaxResult.error(f"请求访问：{request_uri}，认证失败，无法访问系统资源", code=401)))


def render(body: str) -> tuple[int, tuple[tuple[str, str], ...], bytes]:
    """ServletUtils.renderString: HTTP 200, application/json in UTF-8."""
    return 200, (("Content-Type", "application/json;charset=utf-8"),), body.encode("utf-8")


def password_gate() -> tuple[int, tuple[tuple[str, str], ...], bytes]:
    """JwtAuthenticationTokenFilter's answer to a user who must change the factory password."""
    body = '{"code":403,"needChangePwd":true,"msg":"请先修改出厂默认密码"}'
    return 403, (("Content-Type", "application/json;charset=UTF-8"),), body.encode("utf-8")


def gated(login_user, method: str, lookup: str) -> bool:
    """The password gate: the policy requires a change and this request is not on the allowed list."""
    return requiresChange(login_user) and not allowedWhileChanging(method, lookup)


def host_name(host: str) -> str:
    if host.startswith("["):  # IPv6 literal: [::1]:8080
        return host[1 : host.index("]")] if "]" in host else host[1:]
    return host.rsplit(":", 1)[0]


def host_port(host: str | None, default: int) -> int:
    """The port of the Host header, Tomcat's default of 80 when it has none."""
    if host is None:
        return default
    port = (host.rsplit("]", 1)[1] if host.startswith("[") else host.rsplit(":", 1)[1]) if ":" in host else ""
    return int(port) if port.isdigit() else 80


def _effective(port: int, scheme: str | None) -> int:
    return port if port != -1 else (443 if scheme == "https" else 80)
