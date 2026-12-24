"""The pipeline of one request, in the order the Java backend runs it.

Measured on the Java oracle (tests/test_dispatch.py sends the same requests to both):

1. Tomcat parses the request line and Spring Security's firewall screens the target
   (fastbee/web/firewall.py).  What they refuse never reaches the application.
2. Spring Security's chain (fastbee/web/security.py): the Vary headers on everything, CORS (a
   preflight ends here), logout, the JWT session, the forced-password gate, the permitAll rules,
   and for anything else without a session the 401 body at HTTP 200.
3. The XSS filter (XssFilter.java): for a non-GET/DELETE request under /system, /monitor or /tool
   the parameters a handler reads through ``getParameterValues`` are passed through
   EscapeUtil.clean and trimmed, and a JSON body is cleaned before Jackson reads it.
4. Spring MVC: the handler for the path (a path with none gets Boot's 404 page, OPTIONS gets an
   Allow header), the language of the request, the arguments (fastbee/web/binding.py),
   ``@PreAuthorize``, the handler, and its return value written the way its converter does.

Every exception becomes the body GlobalExceptionHandler writes, at HTTP 200 (fastbee/web/errors.py).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import traceback
from typing import Any
from urllib.parse import unquote_plus

from fastbee.app.common.utils.html.escape_util import clean
from fastbee.web import errors, registry, resources, router, security
from fastbee.web.binding import Binder
from fastbee.web.context import current, request_scope
from fastbee.web.firewall import FirewallRejected, Url, screen
from fastbee.web.i18n import message, resolve_language, system_locale
from fastbee.web.jackson import AjaxResult, dumps, iso_date
from fastbee.web.router import Options, ant_match
from fastbee.web.servlet import (
    HttpServletRequest,
    HttpServletResponse,
    MultipartFile,
    ResponseEntity,
    parameters,
)
from fastbee.web.text import java_trim
from fastbee.web.tomcat import Refused, page
from fastbee.web.views import REDIRECT_PREFIX, View, view_locale

log = logging.getLogger("fastbee")

JSON = "application/json"
TEXT = "text/plain;charset=UTF-8"
OCTET = "application/octet-stream"
LANGUAGES_EXCLUDED = ("/v2/api-docs", "/tool/gen/**")  # ResourcesConfig.addInterceptors
DEFAULT_LOCALE = "zh-CN"  # I18nConfig.localeResolver: SessionLocaleResolver's default
REASONS = {
    404: "Not Found",
    405: "Method Not Allowed",
    416: "Requested range not satisfiable",
    500: "Internal Server Error",
}  # HttpStatus reason phrases
HANDLED = (  # the exceptions GlobalExceptionHandler turns into a body without a server log line
    errors.ServiceException,
    errors.UtilException,
    errors.AccessDenied,
    errors.MethodNotSupported,
    errors.MissingPathVariable,
    errors.TypeMismatch,
    errors.BindFailure,
    errors.JavaError,
    errors.JavaBaseException,
)
LOGOUT_METHODS = ("POST", "GET", "PUT", "DELETE")  # LogoutConfigurer's request matchers, in its order
_ABSOLUTE = re.compile(rb"[a-z][a-z0-9+.-]*://", re.IGNORECASE)


class Application:
    """FastBee, wired: the endpoints, the session service, the XSS rules and the pipeline."""

    def __init__(
        self,
        settings,
        token_service,
        *,
        port: int = 80,
        signatures: dict[str, str] | None = None,
        on_logout=None,
    ):
        self.settings = settings
        self.token_service = token_service
        self.port = port
        self.router, self.endpoints = registry.build()
        self.anonymous = security.anonymous_patterns(self.endpoints.values())
        self.signatures = signatures or {}
        self.on_logout = on_logout
        self.xss_enabled = str(settings.get("xss.enabled", "true")).lower() == "true"
        self.xss_patterns = [
            item.strip() for item in str(settings.get("xss.urlPatterns", "")).split(",") if item.strip()
        ]
        self.xss_excludes = [
            item.strip() for item in str(settings.get("xss.excludes", "")).split(",") if item.strip()
        ]

    # --- entry
    def handle(
        self, scope: dict[str, Any], body: bytes, form: Any = None
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        """One request: (HTTP status, headers in order, body)."""
        method: str = scope["method"]
        target: bytes = scope.get("fastbee.target")
        if (
            target is None
        ):  # h11 keeps the target's path as sent; httptools drops what its URL parser takes off
            query = scope["query_string"]
            target = scope["raw_path"] + (b"?" + query if query else b"")
        wire = [(key.decode("latin-1"), value.decode("latin-1")) for key, value in scope["headers"]]
        host, origin = header(wire, "Host"), header(wire, "Origin")
        request_method = header(wire, "Access-Control-Request-Method")

        try:  # 1. the request line
            url = self._screen(method, target, host)
        except _AsteriskOptions:
            return 200, [("Allow", "GET, HEAD, POST, PUT, DELETE, OPTIONS")], b""
        except Refused as refused:
            return (
                refused.status,
                [*refused.headers, ("Content-Type", "text/html;charset=utf-8"), ("Content-Language", "en")],
                refused.body.encode(),
            )
        except FirewallRejected as rejected:
            if security.is_preflight(method, origin, request_method):
                return 403, list(security.VARY), b"Invalid CORS request"
            status, headers, payload = self._whitelabel(500, rejected.request_uri)
            return status, headers, payload

        try:  # 2. the security chain
            cors = security.is_cors_request(origin, host, self.port)
        except security.InvalidOrigin:
            status, headers, payload = self._whitelabel(500, url.request_uri)
            return status, list(security.SECURITY_HEADERS) + headers, payload
        if security.is_preflight(method, origin, request_method):
            requested = [value for key, value in wire if key.lower() == "access-control-request-headers"]
            preflight = security.preflight_headers(origin, not cors, request_method, requested)
            return 200, [*security.VARY, *preflight, *security.X_HEADERS], b""
        chain = (*security.VARY, *(security.cors_headers(origin) if cors else ()))
        json_request = (header(wire, "Content-Type") or "").lower().startswith("application/json")

        query_bytes = target.partition(b"?")[2]
        content_type = header(wire, "Content-Type") or ""
        pairs = parameters(query_bytes) if query_bytes else []
        files: dict[str, list[MultipartFile]] = {}
        if form is not None:  # multipart: the plain parts are parameters, the files are parts
            for key, value in form.multi_items():
                if hasattr(value, "filename"):
                    files.setdefault(key, []).append(
                        MultipartFile(key, value.filename, value.content_type, value.file.read())
                    )
                else:
                    pairs.append((key, str(value)))
        elif content_type.split(";")[0].strip().lower() == "application/x-www-form-urlencoded":
            pairs += parameters(body)

        xss = self._xss(method, url.lookup)
        if xss and content_type.lower().startswith("application/json") and body:
            body = java_trim(clean(body.decode("utf-8", "replace"))).encode("utf-8")
        request = HttpServletRequest(
            method,
            url.request_uri,
            url.lookup,
            query_bytes.decode("latin-1"),
            wire,
            body,
            pairs,
            files,
            scope.get("client"),
            self.port,
            scope,
        )
        request.xss = xss
        response = HttpServletResponse()
        response.request = request
        with request_scope(request):
            if (
                url.lookup == "/logout" and method in LOGOUT_METHODS
            ):  # LogoutFilter, before the session is read
                status, headers, payload = self._rendered(
                    AjaxResult.success(message("user.logout.success", locale=system_locale()))
                )
                self._logout(request)
            else:
                status, headers, payload = self._chain(request, response, url, method)
        head = method == "HEAD"
        if head:
            # Tomcat keeps back what a GET would have written and names its length; an error
            # page's dispatch, and a redirect, write nothing the response counts, so name none
            if (
                payload
                and status not in (204, 304)
                and status not in REASONS
                and not header(headers, "Content-Length")
            ):
                headers = [*headers, ("Content-Length", str(len(payload)))]
            headers = [
                item for item in headers if item[0].lower() != "transfer-encoding"
            ]  # nothing is streamed to a HEAD
        types = (
            [_charset_utf8(item) for item in only(headers, "Content-Type")]
            if json_request
            else only(headers, "Content-Type")
        )
        language = []  # Http11Processor.prepareResponse: Content-Language last, unless the handler wrote one
        if response.locale is not None and not header(headers, "Content-Language"):
            language = [("Content-Language", response.locale)]
        # Tomcat keeps the type, the length and the framing out of the header list and writes them
        # when the response is sent: after every header the servlet set
        early = [
            item
            for item in headers
            if item[0].lower() not in ("content-type", "content-length", "transfer-encoding")
        ]
        last = [*only(headers, "Content-Length"), *only(headers, "Transfer-Encoding")]
        if response.was_reset:  # the servlet reset the response: CORS and Vary were the filters' own
            chain = ()
        return (
            status,
            [*chain, *early, *security.X_HEADERS, *types, *language, *last],
            b"" if head else payload,
        )

    def _screen(self, method: str, target: bytes, host: str | None) -> Url:
        """Tomcat's reading of the request target, then the firewall's."""
        if target == b"*":
            if method == "OPTIONS":
                raise _AsteriskOptions
            raise Refused(400, page(400))
        path, _, query = target.partition(b"?")
        if _ABSOLUTE.match(path):  # absolute-form: Tomcat accepts it only for this server's own host
            scheme, _, rest = path.partition(b"://")
            authority, slash, rest = rest.partition(b"/")
            if scheme.lower() not in (b"http", b"https") or authority.rpartition(b"@")[2].lower() != (
                host or ""
            ).lower().encode("latin-1"):
                raise Refused(400, page(400))
            target = (b"/" + rest if slash else b"/") + (b"?" + query if query else b"")
        return screen(method.encode("ascii"), target)

    # --- 2. the security chain
    def _chain(
        self, request: HttpServletRequest, response: HttpServletResponse, url: Url, method: str
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        """JwtAuthenticationTokenFilter, then FilterSecurityInterceptor, then the servlet."""
        try:
            login_user = self.token_service.getLoginUser(request)
            if login_user is not None:
                previous = getattr(login_user, "needChangePwd", None)
                required = security.requiresChange(login_user)
                if previous != getattr(login_user, "needChangePwd", None):
                    self.token_service.setLoginUser(login_user)
                if required and not security.allowedWhileChanging(method, url.lookup):
                    status, headers, payload = security.password_gate()
                    return status, list(headers), payload
                self.token_service.verifyToken(login_user)
            elif not security.permit_all(method, url.lookup, self.anonymous):
                return self._rendered(
                    AjaxResult.error(f"请求访问：{url.request_uri}，认证失败，无法访问系统资源", code=401)
                )
            current().login_user = login_user  # SecurityContextHolder
            return self._dispatch(request, response, url, method)
        except Exception as error:  # what escapes a filter reaches Boot's error page
            log.error(
                "%s %s failed in a filter: %r\n%s", method, url.request_uri, error, traceback.format_exc()
            )
            return self._whitelabel(500, url.request_uri)

    def _logout(self, request: HttpServletRequest) -> None:
        """LogoutSuccessHandlerImpl: drop the session, queue the login log, answer 退出成功."""
        user = self.token_service.getLoginUser(request)
        if user is not None:
            self.token_service.delLoginUser(user.token)
            if self.on_logout is not None:
                self.on_logout(user.username)

    # --- 4. Spring MVC
    def _dispatch(
        self, request: HttpServletRequest, response: HttpServletResponse, url: Url, method: str
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        try:
            found = self.router.resolve(method, url.lookup)
        except router.NotFound:
            if resources.handles(
                url.lookup
            ):  # the resource handlers are tried after every controller mapping
                return self._resource(url)
            return self._whitelabel(404, url.request_uri)
        except router.MethodNotAllowed as refused:
            return self._handled(
                errors.MethodNotSupported(refused.method),
                response,
                content_disposition(url.request_uri, None),
            )
        if isinstance(found, Options):
            return 200, [("Allow", ",".join(found.allowed)), ("Accept-Patch", "")], b""
        endpoint, variables = found.endpoint, found.variables
        disposition = content_disposition(url.request_uri, found.pattern)
        current().locale = self._language(request, url.lookup)  # LanguageInterceptor
        try:
            value = self._invoke(request, response, endpoint, variables)
        except Exception as error:
            return self._handled(error, response, disposition)
        if isinstance(value, View):
            return self._render(request, response, value)
        return self._write(response, value, endpoint, disposition)

    def _resource(self, url: Url) -> tuple[int, list[tuple[str, str]], bytes]:
        """ResourceHttpRequestHandler.handleRequest for /profile/**: the file, or Boot's error page
        under the headers the handler had set before it sent the error."""
        reply = resources.serve(current().request, HttpServletResponse(), url.lookup)
        if not reply.error:
            return reply.status, list(reply.headers), reply.body
        status, headers, payload = self._whitelabel(reply.status, url.request_uri)
        return status, [*reply.headers, *headers], payload

    def _render(
        self, request: HttpServletRequest, response: HttpServletResponse, view: View
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        """DispatcherServlet.render for a view name: the request's locale goes on the response (the
        lang parameter sets it through LocaleChangeInterceptor), then the RedirectView redirects.
        No HTTP session exists here, so a locale set with lang lasts this one response and no
        JSESSIONID cookie is answered."""
        response.setLocale(view_locale(request))
        if not view.name.startswith(REDIRECT_PREFIX):
            raise NotImplementedError(f"the view {view.name!r} has no port")
        response.sendRedirect(view.name[len(REDIRECT_PREFIX) :])
        return response.status, list(response.headers), bytes(response.body)

    def _invoke(self, request: HttpServletRequest, response: HttpServletResponse, endpoint, variables) -> Any:
        action = registry.handler(endpoint)
        if action is None:
            return AjaxResult.error(f"{endpoint.key}: not ported")
        json_text = request.body.decode("utf-8", "replace") if request.body else None
        arguments = Binder(request, response, endpoint, variables, json_text, self.signatures).arguments()
        for (
            expression
        ) in endpoint.preauthorize:  # method security wraps the handler, after the arguments are bound
            from fastbee.app.framework.web.service.permission_service import preauthorize

            if not preauthorize(expression)():
                raise errors.AccessDenied()
        if endpoint.annotation("RateLimiter") is not None:  # the rate limiter wraps the handler too
            from fastbee.app.framework.aspectj.rate_limiter import doBefore

            doBefore(endpoint, endpoint.annotation("RateLimiter"))
        if endpoint.annotation("Log") is not None:  # the operation log wraps the handler
            from fastbee.app.framework.aspectj.log_aspect import around

            return around(endpoint, arguments, lambda: action(*arguments))
        return action(*arguments)

    def _handled(self, error: Exception, response: HttpServletResponse, disposition: str | None = None):
        if not isinstance(error, HANDLED):  # a port raised something Java never would: keep the traceback
            log.error("a handler raised %r\n%s", error, traceback.format_exc())
        try:
            payload = errors.handle(error)
        except Exception:  # the handler itself failed: the RuntimeException handler's shape
            payload = dumps(AjaxResult.error(str(error) or None))
        _disposition(response, disposition)
        return self._json(
            payload, response, jackson=True
        )  # the @ExceptionHandler methods return AjaxResult too

    def _write(self, response: HttpServletResponse, value: Any, endpoint, disposition: str | None = None):
        """AbstractMessageConverterMethodProcessor.writeWithMessageConverters, which both the
        handler return value and a ResponseEntity go through."""
        if isinstance(value, ResponseEntity):
            response.status = value.status
            for name, item in value.headers:
                response.setHeader(name, item)
            value = value.body
        if value is None:
            return response.status, list(response.headers), bytes(response.body)
        jackson = False
        if isinstance(value, str):
            payload, content_type = value.encode("utf-8"), endpoint.produces or TEXT
        elif isinstance(value, bytes):
            payload, content_type = value, OCTET
        else:
            payload, content_type = dumps(value).encode("utf-8"), JSON
            jackson = True
        _disposition(response, disposition)
        return self._json(payload, response, content_type, jackson=jackson)

    # --- responses the framework writes itself
    def _json(
        self, payload, response: HttpServletResponse, content_type: str = JSON, jackson: bool = False
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        """A body under ``content_type``, unless the response names one already.  ``jackson`` marks
        what MappingJackson2HttpMessageConverter wrote: it flushes its generator, which commits the
        response before it is complete, so Tomcat streams it instead of naming its length."""
        data = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        if not response.containsHeader("Content-Type"):
            response.setHeader("Content-Type", content_type)
            if (
                jackson
                and not response.containsHeader("Transfer-Encoding")
                and not response.containsHeader("Content-Length")
            ):
                response.setHeader("Transfer-Encoding", "chunked")
        return response.status, list(response.headers), data

    def _rendered(self, body: AjaxResult) -> tuple[int, list[tuple[str, str]], bytes]:
        """ServletUtils.renderString: HTTP 200, application/json in UTF-8."""
        status, headers, payload = security.render(dumps(body))
        return status, list(headers), payload

    def _whitelabel(self, status: int, request_uri: str) -> tuple[int, list[tuple[str, str]], bytes]:
        """Spring Boot's error page: {"timestamp", "status", "error", "path"} at the given HTTP status."""
        body = json.dumps(
            {
                "timestamp": iso_date(dt.datetime.now(dt.timezone.utc)),
                "status": status,
                "error": REASONS[status],
                "path": request_uri,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        # the error page is a ResponseEntity too: BasicErrorController.error() goes through the
        # same message converters, on the /error dispatch of the original URI; that dispatch flushes
        # the response before it is complete, so Tomcat streams it instead of naming its length
        headers = [("Content-Type", JSON), ("Transfer-Encoding", "chunked")]
        disposition = content_disposition(request_uri, "/error")
        if disposition is not None:
            headers.insert(0, ("Content-Disposition", disposition))
        return status, headers, body.encode("utf-8")

    # --- interceptors and filters
    def _xss(self, method: str, lookup: str) -> bool:
        """XssFilter.handleExcludeURL: GET and DELETE and the excluded URLs are not filtered."""
        if not self.xss_enabled or method in ("GET", "DELETE"):
            return False
        return any(ant_match(pattern, lookup) for pattern in self.xss_patterns) and not any(
            ant_match(pattern, lookup) for pattern in self.xss_excludes
        )

    def _language(self, request: HttpServletRequest, lookup: str) -> str:
        from fastbee.app.common.utils.security_utils import getLanguage

        if any(ant_match(pattern, lookup) for pattern in LANGUAGES_EXCLUDED):
            return DEFAULT_LOCALE
        return resolve_language(request.getHeader("language"), getLanguage())


class _AsteriskOptions(Exception):
    """OPTIONS *: Tomcat answers it before the application, with an Allow header of its own."""


# AbstractMessageConverterMethodProcessor: extensions a browser may open on its own
SAFE_EXTENSIONS = frozenset(
    "txt text yml properties csv json xml atom rss png jpe jpeg jpg gif wbmp bmp".split()
)


def content_disposition(request_uri: str, pattern: str | None) -> str | None:
    """addContentDispositionHeader: the value of the Content-Disposition header Spring puts on a
    body a message converter writes, or None for none.  Against reflected file download it names
    a text file whenever the request URI ends in an extension that is neither whitelisted nor the
    one the matched pattern itself ends with.  A ".html" is safe only for a handler that can
    produce text/html, which no AjaxResult or String handler can, and no extension maps to a
    media type here (the servlet context declares none), so neither rule is spelled out."""
    filename = request_uri.rpartition("/")[2]
    parameters = ""
    if ";" in filename:  # path parameters after a semicolon are looked at apart
        parameters, filename = filename[filename.index(";") :], filename[: filename.index(";")]
    for name in (filename, parameters):
        extension = _filename_extension(unquote_plus(name))
        if extension and extension.strip():
            extension = extension.lower()
            if extension not in SAFE_EXTENSIONS and not (pattern or "").endswith("." + extension):
                return "inline;filename=f.txt"
    return None


def _filename_extension(path: str) -> str | None:
    """StringUtils.getFilenameExtension: the text after the last dot, when no slash follows it."""
    dot = path.rfind(".")
    if dot == -1 or path.rfind("/") > dot:
        return None
    return path[dot + 1 :]


def _disposition(response: HttpServletResponse, value: str | None) -> None:
    if value is not None and not response.containsHeader("Content-Disposition"):
        status = response.status
        if 200 <= status <= 299 or status >= 400:  # a redirect carries no body to protect
            response.setHeader("Content-Disposition", value)


def header(wire: list[tuple[str, str]], name: str) -> str | None:
    return next((value for key, value in wire if key.lower() == name.lower()), None)


def _charset_utf8(item: tuple[str, str]) -> tuple[str, str]:
    """RepeatableFilter sets the response encoding to UTF-8 for a JSON request, and Tomcat then
    appends it to any content type Spring sets without one."""
    return item if "charset" in item[1].lower() else (item[0], f"{item[1]};charset=UTF-8")


def before(headers: list[tuple[str, str]], name: str) -> list[tuple[str, str]]:
    return [item for item in headers if not item[0].lower() == name.lower()]


def only(headers: list[tuple[str, str]], name: str) -> list[tuple[str, str]]:
    return [item for item in headers if item[0].lower() == name.lower()]
