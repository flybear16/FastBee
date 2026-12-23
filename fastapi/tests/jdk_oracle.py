"""One of the JDK 8 oracle programs under tests/oracle, run against the backend's own jars: the
compiled classes are the reference where a port's arithmetic or formatting must be exact."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
LIB = Path(__file__).resolve().parents[1] / ".run/bootjar/BOOT-INF/lib"
available = (JDK / "javac").exists() and LIB.exists()

requires_jdk = pytest.mark.skipif(not available, reason="JDK 8 or the backend's extracted jars are missing")


def classpath(name: str) -> str:
    """What runs <name>: the backend's jars and tests/oracle, after compiling <name>.java when its class is stale."""
    source, target = ORACLE / f"{name}.java", ORACLE / f"{name}.class"
    if not available:
        pytest.skip("JDK 8 or the backend's extracted jars are missing")
    if not target.exists() or target.stat().st_mtime < source.stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-nowarn",
                "-cp",
                f"{LIB}/*",
                "-d",
                str(ORACLE),
                str(source),
            ],
            check=True,
            capture_output=True,
        )
    return f"{ORACLE}:{LIB}/*"


def run(name: str, stdin: str = "") -> str:
    """The program's stdout for the stdin text."""
    return subprocess.run(
        [str(JDK / "java"), "-cp", classpath(name), name],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
