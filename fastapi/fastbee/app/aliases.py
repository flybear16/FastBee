"""Type registry: MyBatis's typeAliasesPackage (``com.fastbee.**.domain``) and FQCN lookup.

``resolve("SysUser")`` finds a class by simple name among the generated beans, and
``resolve("com.fastbee.common.core.domain.entity.SysUser")`` imports it by package path.
Built-in MyBatis aliases map to Python types.
"""

from __future__ import annotations

import datetime as dt
import importlib
import pkgutil
import re
from decimal import Decimal
from typing import Any

import fastbee.app
from fastbee.web.jackson import JavaBean

BUILTIN: dict[str, Any] = {
    "string": str,
    "_string": str,
    "java.lang.String": str,
    "int": int,
    "_int": int,
    "integer": int,
    "java.lang.Integer": int,
    "short": int,
    "java.lang.Short": int,
    "long": int,
    "_long": int,
    "java.lang.Long": int,
    "boolean": bool,
    "_boolean": bool,
    "java.lang.Boolean": bool,
    "double": float,
    "_double": float,
    "java.lang.Double": float,
    "float": float,
    "java.lang.Float": float,
    "bigdecimal": Decimal,
    "java.math.BigDecimal": Decimal,
    "map": dict,
    "java.util.Map": dict,
    "hashmap": dict,
    "java.util.HashMap": dict,
    "linkedhashmap": dict,
    "java.util.LinkedHashMap": dict,
    "treemap": dict,
    "java.util.TreeMap": dict,
    "hashtable": dict,
    "java.util.Hashtable": dict,
    "properties": dict,
    "java.util.Properties": dict,
    "list": list,
    "arraylist": list,
    "java.util.ArrayList": list,
    "collection": list,
    "date": dt.datetime,
    "java.util.Date": dt.datetime,
    "localdatetime": dt.datetime,
    "java.time.LocalDateTime": dt.datetime,
    "object": object,
    "java.lang.Object": object,
    # fastjson2's JSONObject as a field or parameter type: the untyped tree
}
JSON_OBJECT_ALIASES = {"jsonobject", "com.alibaba.fastjson2.jsonobject"}
BUILTIN = {key.lower(): value for key, value in BUILTIN.items()}
BEAN_PACKAGES = ("domain", "entity", "vo", "dto", "model", "bo", "mq")
# a handler parameter type outside the bean packages: its simple name is no MyBatis alias, but the
# binder reads it in the signature and has to find the class
OUTSIDE_BEANS = {
    "UserEntity": "com.fastbee.web.controller.tool.UserEntity",
    "Direct": "com.fastbee.sip.enums.Direct",  # the @PathVariable enum of /sip/ptz
    "DeCodeBo": "com.fastbee.common.core.iot.response.DeCodeBo",  # the /iot/tool/decode query bean
    # the wechat bodies and results live under com.fastbee.common.wechat, no bean package
    "WeChatLoginBody": "com.fastbee.common.wechat.WeChatLoginBody",
    "WeChatLoginResult": "com.fastbee.common.wechat.WeChatLoginResult",
    "WeChatAppResult": "com.fastbee.common.wechat.WeChatAppResult",
    "WeChatMiniProgramResult": "com.fastbee.common.wechat.WeChatMiniProgramResult",
    "WeChatPhoneInfo": "com.fastbee.common.wechat.WeChatPhoneInfo",
    "WeChatUserInfo": "com.fastbee.common.wechat.WeChatUserInfo",
}
_index: dict[str, type] | None = None


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def module_for(fqcn: str) -> str:
    """The Python module of a Java class: ``com.fastbee.x.y.Z`` -> ``fastbee.app.x.y.z``.
    A class whose module would be named like a sibling package lives in that package's
    ``__init__`` (``com.fastbee.framework.web.domain.Server`` -> ``...domain.server``)."""
    parts = fqcn[len("com.fastbee.") :].split(".")
    return "fastbee.app." + ".".join(parts[:-1] + [_CAMEL.sub("_", parts[-1]).lower()])


def _load_module(dotted: str) -> Any:
    return importlib.import_module(dotted)


def _build_index() -> dict[str, type]:
    """Simple name -> class for the beans defined under the bean packages; a package's __init__ counts."""
    index: dict[str, type] = {}
    for info in pkgutil.walk_packages(fastbee.app.__path__, prefix="fastbee.app."):
        if not set(info.name.split(".")[:-1]) & set(BEAN_PACKAGES):
            continue
        for value in list(vars(_load_module(info.name)).values()):
            if (
                isinstance(value, type)
                and issubclass(value, JavaBean)
                and value is not JavaBean
                and value.__module__ == info.name
            ):
                index.setdefault(value.__name__, value)
    return index


def resolve(name: str) -> Any:
    """The Python type for a Java type name: a MyBatis alias, a simple name or an FQCN."""
    text = name.strip()
    builtin = BUILTIN.get(text.lower())
    if builtin is not None:
        return builtin
    if text.lower() in JSON_OBJECT_ALIASES:
        return None  # fastjson2's untyped tree: the reader treats a None type as the vague one
    if text.startswith("com.fastbee."):
        fqcn, _, inner = text.partition("$")
        try:
            module = _load_module(module_for(fqcn))
            return getattr(module, inner) if inner else getattr(module, fqcn.rsplit(".", 1)[-1])
        except (ImportError, AttributeError) as error:
            raise KeyError(f"no ported class for {text}") from error
    global _index
    if _index is None:
        _index = _build_index()
    if text not in _index and text in OUTSIDE_BEANS:
        return resolve(OUTSIDE_BEANS[text])
    if text not in _index:
        raise KeyError(f"no type alias for {text}")
    return _index[text]
