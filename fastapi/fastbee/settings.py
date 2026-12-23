"""Configuration read from the same application*.yml files the Java backend uses.

`fastbee/resources/application.yml` is merged with `application-<profile>.yml`, then overridden
by command-line arguments (`--server.port=8090`) and environment variables in Spring's relaxed
form (`SERVER_PORT`, `SPRING_REDIS_DATABASE`). The profile comes from `--spring.profiles.active`
or `SPRING_PROFILES_ACTIVE`, else from `spring.profiles.active` in the YAML.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import yaml

ROOT = Path(__file__).resolve().parent
RESOURCES = ROOT / "resources"


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data or {}


def _set(tree: dict, dotted: str, value: Any) -> None:
    keys = dotted.split(".")
    for key in keys[:-1]:
        tree = tree.setdefault(key, {})
    tree[keys[-1]] = value


def _paths(tree: dict, prefix: str = "") -> list[str]:
    out = []
    for key, value in tree.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, dict):
            out += _paths(value, dotted + ".")
        else:
            out.append(dotted)
    return out


def _coerce_like(example: Any, text: str) -> Any:
    """An environment variable is text; give it the type the YAML value has."""
    if isinstance(example, bool):
        return text.lower() in ("true", "1", "yes", "on")
    if isinstance(example, int) and not isinstance(example, bool):
        return int(text)
    if isinstance(example, float):
        return float(text)
    return text


def jdbc_url(url: str) -> dict:
    """Split `jdbc:mysql://host:port/db?options` into its parts."""
    parts = urlsplit(url[len("jdbc:") :])
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    return {
        "host": parts.hostname or "localhost",
        "port": parts.port or 3306,
        "database": parts.path.lstrip("/"),
        "options": query,
    }


def load(argv: list[str] | None = None) -> dict:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = dict(arg.lstrip("-").split("=", 1) for arg in argv if arg.startswith("--") and "=" in arg)
    config = _load(RESOURCES / "application.yml")
    profile = (
        args.get("spring.profiles.active")
        or os.environ.get("SPRING_PROFILES_ACTIVE")
        or config.get("spring", {}).get("profiles", {}).get("active", "dev")
    )
    config = _merge(config, _load(RESOURCES / f"application-{profile}.yml"))
    known = _paths(config)
    for dotted in known:
        env = os.environ.get(_relaxed(dotted))
        if env is not None:
            _set(config, dotted, _coerce_like(_get(config, dotted), env))
    for dotted, value in args.items():
        if dotted in known:
            _set(config, dotted, _coerce_like(_get(config, dotted), value))
    for _ in range(5):  # a placeholder may stand for a value that holds placeholders itself
        before = repr(config)
        _resolve(config, config)
        if repr(config) == before:
            break
    config["profile"] = profile
    return config


_PLACEHOLDER = re.compile(r"\$\{([^:{}]+)(?::([^{}]*))?\}")


def _relaxed(name: str) -> str:
    return name.upper().replace(".", "_").replace("-", "_")


def _lookup(tree: Any, dotted: str) -> Any:
    for key in dotted.split("."):
        if not isinstance(tree, dict) or key not in tree:
            return None
        tree = tree[key]
    return tree


def _resolve(tree: dict, root: dict) -> None:
    """${NAME:default}: the environment variable NAME, else the named property, else the default."""
    for key, value in tree.items():
        if isinstance(value, dict):
            _resolve(value, root)
        elif isinstance(value, str):
            whole = _PLACEHOLDER.fullmatch(value)

            def replacement(match: re.Match, value: str = value) -> str:
                found = os.environ.get(_relaxed(match.group(1)))
                if found is None:
                    found = _lookup(root, match.group(1))
                if found is None:
                    found = match.group(2)
                if found is None:
                    raise ValueError(f"Could not resolve placeholder '{match.group(1)}' in value \"{value}\"")
                return str(found)

            text = _PLACEHOLDER.sub(replacement, value)
            tree[key] = int(text) if whole and re.fullmatch(r"-?\d+", text) else text


_DURATION = re.compile(r"([+-]?\d+)\s*(ns|us|ms|s|m|h|d)?\Z", re.IGNORECASE)
_DURATION_UNITS = {"ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1, "m": 60, "h": 3600, "d": 86400}


def duration_seconds(text: Any) -> float:
    """Spring Boot's simple duration format: `10s`, `-1ms`; a bare number is milliseconds."""
    match = _DURATION.match(str(text).strip())
    if match is None:
        raise ValueError(f"not a duration: {text!r}")
    return int(match.group(1)) * _DURATION_UNITS[(match.group(2) or "ms").lower()]


def _get(tree: dict, dotted: str) -> Any:
    for key in dotted.split("."):
        tree = tree[key]
    return tree


class Settings:
    def __init__(self, data: dict | None = None):
        self.data = load() if data is None else data

    def get(self, dotted: str, default: Any = None) -> Any:
        tree: Any = self.data
        for key in dotted.split("."):
            if not isinstance(tree, dict) or key not in tree:
                return default
            tree = tree[key]
        return tree

    def master(self) -> dict:
        """The master datasource as host, port, database, user and password."""
        master = self.get("spring.datasource.dynamic.datasource.master", {})
        parts = jdbc_url(master.get("url", ""))
        parts.update(user=master.get("username"), password=master.get("password", ""))
        return parts


settings = Settings()
