#!/usr/bin/env python3
"""Capture what the Java backend answers when a request body is missing, endpoint by endpoint.

A @RequestBody parameter that finds no body makes Spring throw HttpMessageNotReadableException with the text
"Required request body is missing: " + the Java method's toGenericString(), which GlobalExceptionHandler
passes through. The text names fully qualified parameter types, so it cannot be rebuilt from the endpoint
inventory alone: this tool asks the oracle (tools/oracle.sh status) and writes what it answered to
fastbee/resources/signatures.json, keyed by endpoint.

Usage (from the fastapi/ project dir):
    uv run tools/gen_signatures.py            # ask the oracle and write the file
    uv run tools/gen_signatures.py --check    # exit 1 when the file no longer matches the oracle
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import conformance
import httpx

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "fastbee" / "resources" / "signatures.json"
ORACLE = ("localhost", 8091)  # tools/oracle.sh status
PREFIX = "Required request body is missing: "
NUMBERS = {
    "Integer",
    "Long",
    "int",
    "long",
    "short",
    "byte",
    "Short",
    "Byte",
    "Float",
    "Double",
    "float",
    "double",
    "BigDecimal",
}

# Endpoints whose path variables or required parameters need more than the sample value.
OVERRIDES: dict[str, str] = {}


def sample(java_type: str) -> str:
    base = java_type.split("<")[0]
    if base.endswith("[]") or base in ("List", "java.util.List", "Set", "java.util.Set"):
        return "1"
    if base in NUMBERS:
        return "1"
    if base in ("Boolean", "boolean"):
        return "true"
    return "1"


def query_of(endpoint: dict) -> str:
    pairs = []
    for param in endpoint["params"]:
        if param.get("kind") in ("query", "header"):
            annotation = next(
                (a for a in param.get("annotations", []) if a.get("name") == "RequestParam"), {}
            )
            name = annotation.get("value") or annotation.get("param_name") or param["name"]
            pairs.append(f"{name}={sample(param['java_type'])}")
    return "&".join(pairs)


def sign_in(client: httpx.Client) -> str:
    return conformance.login(client, 0, conformance.HARNESS_REDIS[1])


def capture() -> tuple[dict[str, str], list[str], int]:
    client = httpx.Client(base_url=f"http://{ORACLE[0]}:{ORACLE[1]}", trust_env=False, timeout=30)
    headers = {"Authorization": f"Bearer {sign_in(client)}"}
    signatures, problems, optional = {}, [], 0
    for endpoint in conformance.load_endpoints():
        bodies = [param for param in endpoint["params"] if param.get("kind") == "body"]
        if not bodies:
            continue
        if any(
            a.get("name") == "RequestBody" and str(a.get("required", "true")).lower() == "false"
            for param in bodies
            for a in param.get("annotations", [])
        ):
            optional += 1  # nothing is missing when the body may be absent
            continue
        if any(param.get("kind") == "file" for param in endpoint["params"]):
            problems.append(f"{endpoint['key']}: has a file parameter as well, not probed")
            continue
        path = OVERRIDES.get(endpoint["key"]) or conformance.probe_path(endpoint)
        query = query_of(endpoint)
        if endpoint["key"] not in OVERRIDES and query:
            path += "?" + query
        method = endpoint["key"].split(" ", 2)[1]  # the key reads "367 POST /system/user"
        request = {
            "method": method,
            "url": path,
            "headers": {**headers, "Content-Type": "application/json"},
            "content": b"",
        }
        response = client.request(**request)
        if response.status_code == 401 or (
            response.status_code == 200 and response.json().get("code") == 401
        ):
            request["headers"]["Authorization"] = f"Bearer {sign_in(client)}"
            response = client.request(**request)
        body = response.json() if response.status_code == 200 else {}
        message = body.get("msg")
        if isinstance(message, str) and message.startswith(PREFIX):
            signatures[endpoint["key"]] = message
        else:
            problems.append(f"{endpoint['key']}: {response.status_code} {response.text[:300]}")
    return signatures, problems, optional


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--check", action="store_true", help="compare the file with the oracle instead of writing it"
    )
    args = parser.parse_args()
    signatures, problems, optional = capture()
    text = json.dumps(signatures, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != text:
            print(f"{TARGET.relative_to(ROOT)} differs from the oracle; run tools/gen_signatures.py")
            return 1
    else:
        TARGET.write_text(text, encoding="utf-8")
    print(
        f"{len(signatures)} body signatures {'verified' if args.check else 'written'} ({optional} optional), file {TARGET.relative_to(ROOT)}"
    )
    for line in problems:
        print(f"not captured: {line}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
