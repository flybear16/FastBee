#!/usr/bin/env python3
"""Every ``fastbee.*`` / ``tools.*`` module the sources import must exist under exactly that name.

Python module names are case-sensitive on Linux and the Java packages keep their camelCase
(``com.fastbee.common.core.thingsModel``), so an import written with another spelling than the
file's raises ModuleNotFoundError at run time only, on the path that reaches it.  ruff does not
resolve imports; this walks the ``import`` statements and asks ``find_spec`` for each one.

Usage (from the fastapi/ project dir):  uv run python tools/import_check.py
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ("fastbee", "tools")


def imported_modules(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] in PACKAGES:
                yield node.lineno, node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in PACKAGES:
                    yield node.lineno, alias.name


def main() -> int:
    missing: dict[str, list[str]] = {}
    for package in PACKAGES:
        for path in sorted((ROOT / package).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for line, module in imported_modules(ast.parse(path.read_text(encoding="utf-8"))):
                if importlib.util.find_spec(module) is None:
                    missing.setdefault(module, []).append(f"{path.relative_to(ROOT)}:{line}")
    for module, where in sorted(missing.items()):
        print(f"{module}: imported at {', '.join(where[:4])}{' ...' if len(where) > 4 else ''}")
    print(f"{'FAIL' if missing else 'ok'}: {len(missing)} unresolvable imports")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
