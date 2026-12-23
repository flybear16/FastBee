#!/usr/bin/env python3
"""Write the tables the Python port of the OWASP sanitizer reads as data.

`fastbee/owasp/` ports the parts of owasp-java-html-sanitizer that compute; the two lookup tables
that are only data — the HTML character references (`HtmlEntities.ENTITY_TRIE`) and the default
CSS schema (`CssSchema.DEFAULT`) — are read from the jar FastBee bundles, by the Java oracle in
`tests/oracle/RichTextOracle.java`, and written to `fastbee/owasp/owasp_data.json`.

Usage (from the fastapi/ project dir):
    uv run python tools/gen_owasp_data.py            # write the file
    uv run python tools/gen_owasp_data.py --check    # exit 1 when the file is stale
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = ROOT / "tests/oracle/RichTextOracle.java"
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
COMMON = ROOT.parent / "springboot/fastbee-common/target/classes"
OUT = ROOT / "fastbee/owasp/owasp_data.json"


def dump() -> dict:
    with tempfile.TemporaryDirectory() as work:
        classpath = ":".join([str(path) for path in sorted(LIB.glob("*.jar"))]) + ":" + str(COMMON)
        subprocess.run(
            [str(JDK / "javac"), "-encoding", "UTF-8", "-nowarn", "-cp", classpath, "-d", work, str(ORACLE)],
            check=True,
            capture_output=True,
        )
        run = subprocess.run(
            [str(JDK / "java"), "-cp", classpath + ":" + work, "org.owasp.html.RichTextOracle", "data"],
            check=True,
            capture_output=True,
        )
        return json.loads(run.stdout.decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report a stale file without changing it")
    args = parser.parse_args()
    if not LIB.exists() or not (JDK / "java").exists() or not (COMMON / "com/fastbee/common/utils/html/RichTextSanitizer.class").exists():
        print("the bundled jars, JDK 8 or the compiled fastbee-common classes are missing")
        return 1
    data = dump()
    text = json.dumps(data, ensure_ascii=False, indent=0, separators=(",", ":")) + "\n"
    if args.check:
        if OUT.exists() and OUT.read_text(encoding="utf-8") == text:
            print(f"{OUT.relative_to(ROOT)} is up to date")
            return 0
        print(f"stale: {OUT.relative_to(ROOT)}")
        return 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(data['entities'])} entities, {len(data['cssProperties'])} css properties")
    return 0


if __name__ == "__main__":
    sys.exit(main())
