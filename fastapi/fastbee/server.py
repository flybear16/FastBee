"""The ASGI application and the way it is run.

``create_app()`` returns the FastAPI application: every HTTP request, whatever its method or
path, goes through ``Application.handle`` on a worker thread, like one Tomcat thread running the
servlet chain.  Nothing is routed or validated by FastAPI; the paths, the argument binding and
the error bodies are the Java backend's, driven by the endpoint inventory (docs/architecture.md).

``main`` runs it under uvicorn with the two things Tomcat does that uvicorn does not.  The HTTP
parser uvicorn uses refuses some request lines itself, before the application runs, with a
plain-text 400; ``_TomcatPage`` makes it send Tomcat's error page for those.  And httptools hands
the application only the path of the request target; ``HttpToolsProtocol`` also passes the target
as it came, for Tomcat's absolute-form rule.

Usage: uv run fastbee-server [--server.port=8080] (any setting of application.yml as --key=value)
"""

from __future__ import annotations

import json
import logging
import sys
from contextlib import asynccontextmanager
from typing import Any

import redis
import uvicorn
from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.formparsers import MultiPartParser
from uvicorn.protocols.http.h11_impl import H11Protocol as _H11
from uvicorn.protocols.http.httptools_impl import HttpToolsProtocol as _HttpTools

from fastbee import logback
from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.common.core.redis.string_redis_template import StringRedisTemplate
from fastbee.app.framework import wiring as framework
from fastbee.app.system import wiring as system
from fastbee.db import engine as db
from fastbee.mybatis.identifier_generator import DefaultIdentifierGenerator
from fastbee.settings import RESOURCES, Settings, duration_seconds, load
from fastbee.web import container
from fastbee.web.dispatch import Application
from fastbee.web.registry import load as load_endpoints
from fastbee.web.tomcat import page

log = logging.getLogger("fastbee")

MAX_PART_SIZE = 20 * 1024 * 1024  # spring.servlet.multipart.max-request-size


def wire(settings: Settings | None = None) -> Application:
    """Build the session services from the configuration and register them as beans."""
    settings = settings or Settings()
    db.configure(**settings.master())
    RuoYiConfig.configure(settings.get("fastbee"))

    spring = settings.get("spring.redis", {})
    client = redis.Redis(
        host=spring.get("host", "localhost"),
        port=int(spring.get("port", 6379)),
        db=int(spring.get("database", 0)),
        password=spring.get("password") or None,
        socket_timeout=duration_seconds(spring.get("timeout", 10)),
        decode_responses=False,
    )
    cache = container.register("com.fastbee.common.core.redis.RedisCache", RedisCache(client))
    container.register("org.springframework.data.redis.core.StringRedisTemplate", StringRedisTemplate(client))
    token = framework.wire(settings, cache)
    system.wire()
    from fastbee.app.ruleEngine import wiring as rule_engine_wiring

    rule_engine_wiring.wire()
    from fastbee.app.mqtt import wiring as mqtt_wiring

    mqtt_wiring.wire()
    from fastbee.app.gateway.boot import wiring as gateway_boot

    gateway_boot.wire(cache)
    wire_quartz()
    signatures = _signatures()
    return Application(
        settings,
        token,
        port=int(settings.get("server.port", 8080)),
        signatures=signatures,
        on_logout=framework.recordLogout,
    )


def wire_quartz() -> None:
    """The Quartz scheduler bean, over the in-memory store, and what the job service does when it
    is constructed (@PostConstruct): the scheduler filled from the job rows; the auto-configuration
    starts it after the context refresh."""
    from fastbee.app.aliases import resolve
    from fastbee.quartz import Scheduler

    def job_factory(job_class: str):
        return resolve(job_class)()

    scheduler = Scheduler(job_factory=job_factory)
    container.register("org.quartz.Scheduler", scheduler)
    container.register(
        "com.baomidou.mybatisplus.core.incrementer.IdentifierGenerator", DefaultIdentifierGenerator()
    )
    container.bean("com.fastbee.data.service.IDeviceJobService").init()
    scheduler.start()


def _signatures() -> dict[str, str]:
    """The "Required request body is missing" text of every endpoint, as the oracle reports it."""
    path = RESOURCES / "signatures.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


async def multipart(scope: dict[str, Any], body: bytes) -> Any:
    """The parts of a multipart/form-data request, as Spring's multipart resolver yields them."""

    async def stream():
        yield body

    content_type = Headers(scope=scope).get("content-type", "")
    if not content_type.split(";")[0].strip().lower().startswith("multipart/"):
        return None
    return await MultiPartParser(
        Headers(scope=scope), stream(), max_files=1000, max_fields=1000, max_part_size=MAX_PART_SIZE
    ).parse()


DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}


class Dispatcher:
    """A pure ASGI middleware that answers every HTTP request itself."""

    def __init__(self, app, application: Application):
        self.app = app
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] in DOCS_PATHS:  # FastAPI's own OpenAPI page, below the Java contract
            return await self.app(scope, receive, send)
        if scope["path"].startswith("/druid"):  # the stat-view-servlet's paths, outside Spring MVC as on Java
            from fastbee.db import druid_console

            if await druid_console.handle(scope, receive, send):
                return
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        try:
            form = await multipart(scope, body)
            status, headers, payload = await run_in_threadpool(self.application.handle, scope, body, form)
        except Exception as error:  # a bug in the pipeline: Boot's 500 page
            log.exception("the pipeline failed: %r", error)
            status, headers, payload = self.application._whitelabel(500, scope.get("path", ""))
        if (
            scope["method"] != "HEAD"
            and status not in (204, 304)
            and not {name.lower() for name, _ in headers}
            & {
                "content-length",
                "transfer-encoding",
            }
        ):
            headers = [
                *headers,
                ("content-length", str(len(payload))),
            ]  # Tomcat buffers what a servlet writes and names its length; a HEAD names its own
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(name.encode("latin-1"), value.encode("latin-1")) for name, value in headers],
            }
        )
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else payload})


def create_app(settings: Settings | None = None) -> FastAPI:
    """The application uvicorn runs: ``fastbee.app:app`` after ``wire`` has configured it."""
    application = wire(settings)
    app = FastAPI(
        title="FastBee",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=_broker_lifespan,
    )
    _register_inventory(app)
    app.add_middleware(Dispatcher, application=application)
    return app


@asynccontextmanager
async def _broker_lifespan(app: FastAPI):
    """The embedded MQTT broker (MQTTBootStrap's two @Bean servers) starts and stops with the
    application, on uvicorn's event loop; the gateway boot (StartBoot, the ApplicationRunner)
    follows once the broker listens.  SipLayer's two beans are singletons too: built here, the
    UDP listening point opening with SIP enabled."""
    import asyncio

    from fastbee.app.gateway.boot import wiring as gateway_boot
    from fastbee.app.mqtt import wiring
    from fastbee.app.sip.server import sip_layer
    from fastbee.web import container

    await wiring.start_broker()
    sip_layer.createSipFactory()
    sip_layer.udpSipServer()
    await sip_layer.start_listener()  # SipLayer.startUdpListener: the UDP listening point
    await gateway_boot.start()
    # @EventListener(ApplicationReadyEvent.class) MediaServerServiceImpl.syncMediaHookSecurity:
    # with SIP enabled it provisions each node's hook token and pushes the hook config to ZLM
    # (the ZLM call blocks to its timeout, as the ZLM call in createSipFactory does)
    if container.bean("com.fastbee.sip.conf.SysSipConfig").isEnabled():
        await asyncio.to_thread(
            container.bean("com.fastbee.sip.service.IMediaServerService").syncMediaHookSecurity
        )
    yield
    await sip_layer.stop_listener()
    await wiring.stop_broker()


def _register_inventory(app: FastAPI) -> None:
    """The OpenAPI schema lists every endpoint of the Java contract, grouped by module tag.  The
    dispatcher answers the requests before any route would run; the routes only populate /docs."""
    for endpoint in load_endpoints():
        methods = [m.lower() for m in endpoint.methods] or ["get"]
        app.add_api_route(endpoint.paths[0], _catalog_stub, methods=methods, name=endpoint.key)


async def _catalog_stub() -> dict:
    return {}


# ---------------------------------------------------------------- running it


class _TomcatPage:
    def send_400_response(self, msg: str) -> None:
        body = page(400).encode()
        headers = [(b"content-type", b"text/html;charset=utf-8"), (b"content-language", b"en")]
        if isinstance(self, _HttpTools):
            content = [b"HTTP/1.1 400 Bad Request\r\n"]
            for name, value in self.server_state.default_headers:
                content += [name, b": ", value, b"\r\n"]
            for name, value in headers:
                content += [name, b": ", value, b"\r\n"]
            content += [
                b"content-length: " + str(len(body)).encode() + b"\r\n",
                b"connection: close\r\n\r\n",
                body,
            ]
            self.transport.write(b"".join(content))
        else:
            import h11

            for event in (
                self.conn.send(
                    h11.Response(
                        status_code=400,
                        headers=[
                            *headers,
                            (b"content-length", str(len(body)).encode()),
                            (b"connection", b"close"),
                        ],
                    )
                ),
                self.conn.send(h11.Data(data=body)),
                self.conn.send(h11.EndOfMessage()),
            ):
                self.transport.write(event)
        self.transport.close()


class HttpToolsProtocol(_TomcatPage, _HttpTools):
    def on_headers_complete(self) -> None:
        self.scope["fastbee.target"] = self.url  # the request target as it came on the request line
        super().on_headers_complete()


class H11Protocol(_TomcatPage, _H11):
    pass  # raw_path already holds the target's path as it came


def main(argv: list[str] | None = None) -> int:
    config = Settings(load(list(sys.argv[1:] if argv is None else argv)))
    logback.configure(config)  # logback.xml: the console and the files under log.path
    uvicorn.run(
        "fastbee.server:create_app",
        host=str(config.get("server.address") or "0.0.0.0"),
        port=int(config.get("server.port", 8080)),
        http=HttpToolsProtocol,
        factory=True,
        server_header=False,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
