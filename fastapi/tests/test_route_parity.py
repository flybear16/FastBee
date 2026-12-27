"""Route parity: every deployed endpoint of the Java backend's inventory is routed, and the
endpoints whose action is still a stub are exactly the ones docs/inventory/stubs.txt names."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fastbee.web import registry
from fastbee.web.router import MethodNotAllowed, NotFound, Options

ROOT = Path(__file__).resolve().parent.parent
ENDPOINTS = registry.load()


def probe(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_the_inventory_counts_427_java_endpoints_plus_16_python_only():
    """427 records come from the Java backend's inventory; 16 serve fastbee-app calls the Java
    upstream never had (fastbee-port/python-only), so the oracle has no route to compare."""
    assert sum(1 for e in ENDPOINTS if e.module != "fastbee-port/python-only") == 427
    assert sum(1 for e in ENDPOINTS if e.module == "fastbee-port/python-only") == 16


def test_the_30_endpoints_of_fastbee_http_are_deployed():
    """The Forest sample plugin joined the deployment on 2026-12-27 (39596846 wired its jar into
    fastbee-admin, whose BOOT-INF/lib had never carried it): the oracle answers its 30 routes for
    real, so every inventory endpoint is deployed and the candidate routes them all."""
    assert not [endpoint for endpoint in ENDPOINTS if not endpoint.deployed]
    http = [endpoint for endpoint in ENDPOINTS if endpoint.module == "fastbee-plugs/fastbee-http"]
    assert len(http) == 30
    router, _ = registry.build(ENDPOINTS)
    for endpoint in http:
        for path in endpoint.paths:
            for method in endpoint.methods or ("GET",):
                try:
                    router.resolve(method, probe(path))
                except NotFound:
                    pytest.fail(f"{method} {path} is not routed")


@pytest.mark.parametrize("endpoint", [e for e in ENDPOINTS if e.deployed], ids=lambda endpoint: endpoint.key)
def test_every_endpoint_is_routed_for_each_of_its_mappings(endpoint):
    router, _ = registry.build(ENDPOINTS)
    for path in endpoint.paths:
        for method in endpoint.methods or ("GET",):
            try:
                match = router.resolve(method, probe(path))
            except NotFound:
                pytest.fail(f"{method} {path} is not routed")
            assert match.endpoint is endpoint or isinstance(match, Options), (
                f"{method} {path} resolves elsewhere"
            )


def test_a_path_with_variables_resolves_to_the_endpoint_that_owns_it():
    """With "1" in every variable, a broader pattern can shadow a narrower one; name the cases."""
    router, _ = registry.build(ENDPOINTS)
    shadowed = []
    for endpoint in ENDPOINTS:
        if not endpoint.deployed:
            continue
        for path in endpoint.paths:
            for method in endpoint.methods or ("GET",):
                try:
                    match = router.resolve(method, probe(path))
                except MethodNotAllowed:
                    continue
                if not isinstance(match, Options) and match.endpoint is not endpoint:
                    shadowed.append(f"{method} {path} -> {match.endpoint.key}")
    assert not shadowed, "\n".join(shadowed)


def test_the_stub_list_names_exactly_the_endpoints_without_a_ported_action():
    sys_path = ROOT / "tools"
    import sys

    sys.path.insert(0, str(sys_path))
    import stubs

    text, _ = stubs.render()
    assert (ROOT / "docs" / "inventory" / "stubs.txt").read_text(encoding="utf-8") == text


def test_the_welcome_page_is_ported():
    welcome = next(endpoint for endpoint in ENDPOINTS if endpoint.paths == ("/",))
    assert callable(registry.handler(welcome))
