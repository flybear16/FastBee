"""Spring's singleton beans, by Java class name.

``bean("com.fastbee.system.service.ISysUserService")`` builds the ported class once and returns
the same object afterwards, as the container injects one ``@Service`` everywhere.  An interface
name resolves to its implementation (``ISysUserService`` -> ``SysUserServiceImpl``), and a MyBatis
mapper interface gets the engine's proxy for its namespace.  Framework objects that Java builds
in a ``@Bean`` method with constructor arguments are registered by the application
(``register``) and fetched by the same call.
"""

from __future__ import annotations

import importlib
from typing import Any

_beans: dict[str, Any] = {}


def bean(fqcn: str) -> Any:
    """The singleton for a Java class."""
    if fqcn not in _beans:
        _beans[fqcn] = _build(fqcn)
    return _beans[fqcn]


def register(fqcn: str, instance: Any) -> Any:
    _beans[fqcn] = instance
    return instance


def reset() -> None:
    _beans.clear()


def _build(fqcn: str) -> Any:
    if ".mapper." in fqcn:
        from fastbee.mybatis.engine import namespace

        return namespace(fqcn)
    return _class(fqcn)()


def _class(fqcn: str) -> type:
    from fastbee.app.aliases import module_for

    package, _, simple = fqcn.rpartition(".")
    module = _import(module_for(fqcn))
    klass = getattr(module, simple, None) if module is not None else None
    if klass is None and simple.startswith("I"):  # an interface: the container injects the Impl
        return _class(f"{package}.impl.{simple[1:]}Impl")
    if klass is None:
        raise KeyError(f"no ported class for {fqcn}")
    return klass


def _import(dotted: str) -> Any:
    try:
        return importlib.import_module(dotted)
    except ModuleNotFoundError as error:
        if error.name != dotted:  # a module this one imports is missing
            raise
        return None
