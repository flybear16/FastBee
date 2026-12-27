"""Every endpoint of the Java backend, from the inventory, with the handler that answers it.

The inventory (``docs/inventory/endpoints.json``, copied to ``fastbee/resources`` by
``tools/sync_resources.py``) has one record per handler method: its mapping, parameters and
security annotations.  ``build`` turns the records into a router and a table by key; a handler
whose port does not exist yet is answered by ``unported`` until it is.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastbee.settings import RESOURCES
from fastbee.web.router import Router

INVENTORY = RESOURCES / "endpoints.json"
# Modules the backend did not ship when they were ported.  fastbee-plugs/fastbee-http (the Forest
# sample plugin) joined the deployment with commit 39596846: its jar ships in fastbee-admin's
# BOOT-INF/lib now and the oracle answers its 30 paths for real, so the set is empty.
UNDEPLOYED_MODULES = frozenset()


@dataclass(frozen=True)
class Param:
    kind: str  # path | query | body | file | header | servlet
    name: str
    java_type: str
    annotations: tuple[dict, ...]
    line: int

    def annotation(self, name: str) -> dict | None:
        return next((item for item in self.annotations if item.get("name") == name), None)


@dataclass(frozen=True)
class Endpoint:
    key: str  # "367 POST /system/user"
    module: str
    java_method: str  # com.fastbee.web.controller.system.SysUserController#add
    file: str
    line: int
    end_line: int
    paths: tuple[str, ...]
    methods: tuple[str, ...]  # empty: any method
    returns: str
    streams_response: bool
    params: tuple[Param, ...]
    annotations: tuple[dict, ...]
    class_annotations: tuple[dict, ...]
    consumes: str | None
    produces: str | None
    security: dict

    @property
    def deployed(self) -> bool:
        return self.module not in UNDEPLOYED_MODULES

    @property
    def controller(self) -> str:
        return self.java_method.partition("#")[0]

    @property
    def action(self) -> str:
        return self.java_method.partition("#")[2]

    @property
    def preauthorize(self) -> tuple[str, ...]:
        return tuple(self.security.get("preauthorize", ()))

    @property
    def permit_all(self) -> bool:
        return bool(self.security.get("permit_all"))

    def annotation(self, name: str) -> dict | None:
        """The method-level annotation, with its arguments."""
        return next((item for item in self.annotations if item.get("name") == name), None)

    def class_annotation(self, name: str) -> dict | None:
        return next((item for item in self.class_annotations if item.get("name") == name), None)


def load(path: Path = INVENTORY) -> list[Endpoint]:
    records = json.loads(path.read_text(encoding="utf-8"))
    return [
        Endpoint(
            key=record["key"],
            module=record["module"],
            java_method=record["java_method"],
            file=record["file"],
            line=record["line"],
            end_line=record["end_line"],
            paths=tuple(record["paths"]),
            methods=tuple(record["http_methods"]),
            returns=record["returns"],
            streams_response=record["streams_response"],
            params=tuple(
                Param(p["kind"], p["name"], p["java_type"], tuple(p["annotations"]), p["line"])
                for p in record["params"]
            ),
            annotations=tuple(record["annotations"]),
            class_annotations=tuple(record.get("class_annotations", ())),
            consumes=record.get("consumes"),
            produces=record.get("produces"),
            security=record.get("security", {}),
        )
        for record in records
    ]


def build(endpoints: list[Endpoint] | None = None) -> tuple[Router, dict[str, Endpoint]]:
    """The router over every deployed endpoint (an undeployed one is a 404, as on the Java
    backend), and the endpoints by key."""
    endpoints = endpoints if endpoints is not None else load()
    return Router([endpoint for endpoint in endpoints if endpoint.deployed]), {
        endpoint.key: endpoint for endpoint in endpoints
    }


def handler(endpoint: Endpoint) -> Any:
    """The ported controller action, or None while it is not ported.  Ported means the controller
    class declares the action; the bean is looked up when the action is called, so this works
    before the framework beans are wired (tools/stubs.py, tests)."""
    from fastbee.web import container

    try:
        getattr(container._class(endpoint.controller), endpoint.action)
    except (ImportError, AttributeError, KeyError):
        return None

    def action(*arguments):
        return getattr(container.bean(endpoint.controller), endpoint.action)(*arguments)

    return action
