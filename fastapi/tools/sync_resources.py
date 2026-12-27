#!/usr/bin/env python3
"""Copy the Java backend's data resources into the Python project, verbatim.

The replica executes the same mapper XML, reads the same message bundles, starts from the
same YAML configuration and serves the same endpoint inventory as the Spring Boot backend.
This tool copies them so the Python package is self-contained, and reports files whose copy
no longer matches the source.

Usage (from the fastapi/ project dir):
    uv run tools/sync_resources.py            # copy and report
    uv run tools/sync_resources.py --check    # exit 1 when any copy is stale or missing
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JAVA = ROOT.parent / "springboot"
APP = ROOT / "fastbee"

# (base directory, glob under it, destination directory under APP)
COPIES = (
    (JAVA, "**/src/main/resources/mapper/**/*Mapper.xml", "mapper_xml"),
    (JAVA, "fastbee-admin/src/main/resources/i18n/messages*.properties", "resources/i18n"),
    (JAVA, "fastbee-admin/src/main/resources/mybatis/mybatis-config.xml", "resources/mybatis"),
    (JAVA, "fastbee-admin/src/main/resources/application*.yml", "resources"),
    (ROOT, "docs/inventory/endpoints.json", "resources"),  # written by tools/java_inventory.py
    # the generator's configuration and the templates that are not about Java: vue, js, sql, xml
    (JAVA, "fastbee-plugs/fastbee-generator/src/main/resources/generator.yml", "resources"),
    (JAVA, "fastbee-plugs/fastbee-generator/src/main/resources/vm/xml/*.vm", "app/generator/templates"),
    (JAVA, "fastbee-plugs/fastbee-generator/src/main/resources/vm/sql/**/*.vm", "app/generator/templates"),
    (JAVA, "fastbee-plugs/fastbee-generator/src/main/resources/vm/js/*.vm", "app/generator/templates"),
    (JAVA, "fastbee-plugs/fastbee-generator/src/main/resources/vm/vue/*.vm", "app/generator/templates"),
)
MODULES = APP / "mapper_xml" / "_modules.json"  # mapper path -> the jar it is packed in


def sources(base: Path, pattern: str) -> list[Path]:
    return sorted(p for p in base.glob(pattern) if "/target/" not in p.as_posix())


def module_jars() -> dict[str, str]:
    """The jar each mapper XML is in inside the running backend, by its path under mapper_xml."""
    version = re.search(r"<fastbee.version>([^<]+)</fastbee.version>", (JAVA / "pom.xml").read_text("utf-8"))
    jars = {}
    for src in sources(JAVA, COPIES[0][1]):
        module = src.parts[src.parts.index("src") - 1]
        jars["/".join(src.parts[src.parts.index("mapper") + 1 :])] = f"{module}-{version.group(1)}.jar"
    if MODULES.exists():  # python-only mapper XMLs carry no jar; keep their manual registrations
        for path, jar in json.loads(MODULES.read_text("utf-8")).items():
            if path not in jars:
                jars[path] = jar
    return jars


def sync(check_only: bool) -> int:
    stale, copied = [], 0
    modules = module_jars()
    if check_only and json.loads(MODULES.read_text("utf-8")) != modules:
        stale.append(f"{MODULES.relative_to(ROOT)} <- the mapper modules of the Java backend")
    elif not check_only and (not MODULES.exists() or json.loads(MODULES.read_text("utf-8")) != modules):
        MODULES.write_text(json.dumps(modules, indent=1, sort_keys=True) + "\n", "utf-8")
    for base, pattern, target in COPIES:
        for src in sources(base, pattern):
            if "/mapper/" in pattern:
                dst = APP / target / Path(*src.parts[src.parts.index("mapper") + 1 :])
            elif "/vm/" in pattern:
                dst = APP / target / Path(*src.parts[src.parts.index("vm") :])
            else:
                dst = APP / target / src.name
            if dst.exists() and dst.read_bytes() == src.read_bytes():
                continue
            stale.append(f"{dst.relative_to(ROOT)} <- {src.relative_to(ROOT.parent)}")
            if not check_only:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                copied += 1
    total = sum(len(sources(base, pattern)) for base, pattern, _ in COPIES)
    if check_only:
        for line in stale:
            print(f"stale: {line}")
        print(f"{len(stale)} of {total} resource copies differ from the Java sources")
        return 1 if stale else 0
    print(f"copied {copied}, up to date {total - copied}, total {total}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--check", action="store_true", help="report stale copies without changing anything")
    args = parser.parse_args()
    return sync(args.check)


if __name__ == "__main__":
    sys.exit(main())
