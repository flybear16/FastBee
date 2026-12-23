#!/usr/bin/env python3
"""Fetch the Excel export fixtures of tests/test_excel_util.py from the Java oracle.

Each file is the body the oracle answers to one export on the seed database, so the rows
are the ones the tests render from their own copy of the seed.  The oracle database is
restored from the snapshot first.  Run it after a change to the Java export code, to
`ExcelUtil`'s annotations, or to the seed.

Usage (from the fastapi/ project dir, with the oracle running):
    uv run python tools/excel_fixtures.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "excel"
EXPORTS = {
    "dict_type_oracle.xlsx": "/system/dict/type/export",
    "dict_data_oracle.xlsx": "/system/dict/data/export",
    "config_oracle.xlsx": "/system/config/export",
}


def main() -> int:
    conformance.reset_state("fastbee_oracle", 0, conformance.HARNESS_REDIS[1])
    with httpx.Client(base_url="http://localhost:8091", timeout=60, trust_env=False) as client:
        logins = conformance.login_log_rows("fastbee_oracle")
        headers = {"Authorization": f"Bearer {conformance.login(client, 0, conformance.HARNESS_REDIS[1])}"}
        conformance.await_login_log("fastbee_oracle", logins)
        for name, path in EXPORTS.items():
            response = client.post(path, headers=headers)
            if not conformance.xlsx_capture.is_xlsx(response.content):
                sys.exit(f"{path} answered {response.status_code} {response.text[:200]}")
            (FIXTURES / name).write_bytes(response.content)
            print(f"{name}: {len(response.content)} bytes from POST {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
