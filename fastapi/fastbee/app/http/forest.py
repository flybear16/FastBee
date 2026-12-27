"""The Forest HTTP client equivalent (com.dtflys.forest): the outbound calls the plugin's client
interfaces make, and the failure a request template raises for a variable the configuration does
not define (application.yml has no giteeUrl and no idServiceUrl)."""

from __future__ import annotations

import httpx

from fastbee.web.errors import JavaError
from fastbee.web.jackson import HashMap

FOREST_EXCEPTION = "com.dtflys.forest.exceptions.ForestRuntimeException"
# the clients' @BaseRequest(baseURL = "localhost:8080"): the development instance this deployment
# self-calls, hardcoded on both sides
DEV_INSTANCE = "http://localhost:8080"
AMAP_REGEO = "http://ditu.amap.com/service/regeo"  # Amap's @Get template


def cannot_resolve(variable: str, method: str, annotation: str, attribute: str, value: str) -> JavaError:
    """Forest's failure where a client method builds its request: the template references a
    variable no configuration value and no @BindingVar provides."""
    return JavaError(
        f"[Forest] Cannot resolve variable '{variable}'\n\n"
        f"\t[From Template]\n"
        f"\tmethod: {method}\n"
        f"\tannotation: {annotation}\n"
        f"\tattribute: {attribute} = \"{value}\"\n",
        FOREST_EXCEPTION,
    )


def request(method: str, url: str, **kwargs) -> httpx.Response:
    """One Forest call.  trust_env off: the machine's proxies must not take the localhost
    self-calls or the amap call, and the redirects followed like Java's HttpClient does (the amap
    template URL answers a 301 to its https form).  A connection failure is the runtime exception."""
    try:
        with httpx.Client(trust_env=False, timeout=30.0, follow_redirects=True) as client:
            return client.request(method, url, **kwargs)
    except httpx.RequestError as error:
        raise JavaError(f"[Forest] {type(error).__name__}: {error}", FOREST_EXCEPTION) from error


def read_json(url: str):
    """A Forest GET whose dataType is json and whose return type is a raw Map: fastjson2's
    JSON.parseObject(text, Map.class) makes the top level a HashMap (its bucket order) and the
    nested objects JSONObjects (the source order of the JSON)."""
    return HashMap(request("GET", url).json())
