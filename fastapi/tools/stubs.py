#!/usr/bin/env python3
"""List the endpoints whose controller action is not ported yet.

The router answers every inventoried endpoint; until its action is ported, the answer is the
stub "N METHOD /path: not ported".  This tool writes that list to docs/inventory/stubs.txt so
the remaining work has one file that names it, and reports the count per module.

Usage (from the fastapi/ project dir):
    uv run tools/stubs.py            # write docs/inventory/stubs.txt
    uv run tools/stubs.py --check    # exit 1 when the file is out of date
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastbee.web import registry

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs" / "inventory" / "stubs.txt"


def stubs() -> list[registry.Endpoint]:
    return [
        endpoint
        for endpoint in registry.load()
        if endpoint.deployed and registry.handler(endpoint) is None
    ]


def render() -> tuple[str, Counter]:
    pending = stubs()
    lines = [f"{endpoint.key}\t{endpoint.java_method}" for endpoint in pending]
    return "\n".join(lines) + ("\n" if lines else ""), Counter(endpoint.module for endpoint in pending)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--check", action="store_true", help="compare the file with the code instead of writing it"
    )
    args = parser.parse_args()
    text, modules = render()
    total = len(registry.load())
    if args.check:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != text:
            print(f"{TARGET.relative_to(ROOT)} is out of date; run tools/stubs.py")
            return 1
    else:
        TARGET.write_text(text, encoding="utf-8")
    print(f"{len(text.splitlines())} stubs of {total} endpoints, file {TARGET.relative_to(ROOT)}")
    for module, count in sorted(modules.items()):
        print(f"  {module}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
