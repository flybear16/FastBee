#!/usr/bin/env python3
"""Writes the two MIME tables a static resource's Content-Type is read from into
fastbee/resources/mime/: the servlet context's table, and Spring's mime.types that completes it.

The context's table is Spring Boot's MimeMappings.DEFAULT, which TomcatServletWebServerFactory hands
to Tomcat one addMimeMapping at a time.  It is hardcoded in the class's static initializer, so
tests/oracle/MimeMappingsDump.java prints it; the embedded Tomcat's own MimeTypeMappings.properties
is never loaded (only Tomcat.addWebapp reads it, which Boot does not call).  Where that table gives
nothing or application/octet-stream, MediaTypeFactory's mime.types answers; it is copied from the
spring-web jar as it is.  The code that reads both is fastbee/web/resources.py.

Usage (from the fastapi/ project dir):
    uv run tools/gen_mime_types.py
"""

from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
LIB = ROOT / ".run" / "bootjar" / "BOOT-INF" / "lib"
SOURCE = ROOT / "tests" / "oracle" / "MimeMappingsDump.java"
TARGET = ROOT / "fastbee" / "resources" / "mime"
SPRING_TYPES = ("spring-web-5.3.39.jar", "org/springframework/http/mime.types")


def dump() -> bytes:
    subprocess.run(
        [
            str(JDK / "javac"),
            "-encoding",
            "UTF-8",
            "-nowarn",
            "-cp",
            f"{LIB}/*",
            "-d",
            str(SOURCE.parent),
            str(SOURCE),
        ],
        check=True,
    )
    run = subprocess.run(
        [str(JDK / "java"), "-cp", f"{SOURCE.parent}:{LIB}/*", SOURCE.stem], capture_output=True, check=True
    )
    return run.stdout


def write(name: str, data: bytes) -> None:
    target = TARGET / name
    if not target.exists() or target.read_bytes() != data:
        target.write_bytes(data)
        print(f"wrote {target.relative_to(ROOT)} ({data.count(b'\n')} lines)")


def main() -> int:
    if not (JDK / "java").exists() or not LIB.exists():
        print("JDK 8 or the backend's extracted jars are missing")
        return 1
    TARGET.mkdir(parents=True, exist_ok=True)
    write("boot.properties", dump())
    with zipfile.ZipFile(LIB / SPRING_TYPES[0]) as archive:
        write("spring.types", archive.read(SPRING_TYPES[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
