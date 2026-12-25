#!/usr/bin/env python3
"""Write the collation table the port of java.text.Collator (Locale.CHINA) reads as data.

The zh_CN collator is a RuleBasedCollator over the JDK's own rule tables.  What a character
collates to is only data: the collation elements the JDK's CollationElementIterator yields for
every BMP character, read from the JDK by tests/oracle/CollationOracle.java and written to
fastbee/web/collation_data.json (the primary order of single-element characters, compressed;
the characters that are not one plain element listed beside it).

Usage (from the fastapi/ project dir):
    uv run python tools/gen_collation_data.py            # write the file
    uv run python tools/gen_collation_data.py --check    # exit 1 when the file is stale
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = ROOT / "tests/oracle/CollationOracle.java"
OUT = ROOT / "fastbee/web/collation_data.json"


def dump() -> dict:
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(
            [str(JDK / "javac"), "-encoding", "UTF-8", "-nowarn", "-d", work, str(ORACLE)],
            check=True,
            capture_output=True,
        )
        run = subprocess.run(
            [str(JDK / "java"), "-cp", work, "CollationOracle", "table"],
            check=True,
            capture_output=True,
            text=True,
        )
    lines = dict(line.split(" ", 1) for line in run.stdout.splitlines() if " " in line)
    strength, decomposition = int(lines["strength"]), int(lines["decomposition"])
    if (strength, decomposition) != (2, 0):  # TERTIARY, NO_DECOMPOSITION: what the port compares with
        raise SystemExit(f"unexpected zh_CN collator: strength {strength}, decomposition {decomposition}")
    primary = bytes.fromhex(lines["primary"])
    if len(primary) != 65536 * 2:
        raise SystemExit(f"primary table has {len(primary)} bytes")
    special = {}
    for entry in lines["special"].split(";"):
        if not entry:
            continue
        code, _, rest = entry.partition(":")
        special[code] = rest
    return {
        "strength": strength,
        "decomposition": decomposition,
        "primary": base64.b64encode(zlib.compress(primary, 9)).decode("ascii"),
        "special": special,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report a stale file without changing it")
    args = parser.parse_args()
    data = dump()
    text = json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n"
    if args.check:
        if OUT.exists() and OUT.read_text(encoding="utf-8") == text:
            print(f"{OUT.relative_to(ROOT)} is up to date")
            return 0
        print(f"stale: {OUT.relative_to(ROOT)}")
        return 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(data['special'])} special characters, {len(text)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
