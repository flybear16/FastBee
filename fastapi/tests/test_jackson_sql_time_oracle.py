"""A Map result's date and time values must print as Jackson prints the driver's classes.

The oracle is tests/oracle/JacksonSqlTimeOracle.java: Jackson 2.12.7 and Spring's
Jackson2ObjectMapperBuilder from the jars FastBee bundles, built the way Spring Boot builds the
backend's mapper (dates as text, the default zone, the modules on the classpath).  A resultType of
Map gives MyBatis the driver's own objects (fastbee/mybatis/jdbc_types.py stands in for them), and
Jackson picks the serializer by that runtime class.
"""

import datetime as dt
import subprocess
from pathlib import Path

import pytest

from fastbee.mybatis import jdbc_types
from fastbee.web import jackson

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
ORACLE = Path(__file__).parent / "oracle"
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
EPOCH_8 = dt.datetime(1970, 1, 1, 8)  # the epoch as the driver gives datetimes: a GMT+8 wall clock

pytestmark = pytest.mark.skipif(
    not LIB.exists() or not (JDK / "java").exists(),
    reason="the bundled jars (extracted from the built jar) or JDK 8 are missing",
)


@pytest.fixture(scope="session")
def compiled():
    classpath = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar")))
    subprocess.run(
        [
            str(JDK / "javac"),
            "-encoding",
            "UTF-8",
            "-cp",
            classpath,
            "-d",
            str(ORACLE),
            str(ORACLE / "JacksonSqlTimeOracle.java"),
        ],
        check=True,
    )
    return classpath


def java(compiled, *args: str) -> list[str]:
    run = subprocess.run(
        [str(JDK / "java"), "-cp", f"{ORACLE}:{compiled}", "JacksonSqlTimeOracle", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.splitlines()


def millis(wall: dt.datetime) -> int:
    return round((wall - EPOCH_8).total_seconds() * 1000)


def test_map_values_print_as_jackson_prints_the_drivers_classes(compiled):
    walls = [
        dt.datetime(2026, 12, 20, 15, 29, 40),
        dt.datetime(2021, 1, 1, 0, 0, 0),
        dt.datetime(1999, 12, 31, 23, 59, 59, 123000),
    ]
    walls += [
        dt.datetime(2024, 2, 29, 6, 30, 30, 500000),
        dt.datetime(1970, 1, 1, 8),
        dt.datetime(2038, 1, 19, 3, 14, 8),
    ]
    locals_ = [
        dt.datetime(2026, 12, 20, 15, 29, 40),
        dt.datetime(2026, 12, 20, 15, 29, 40, 500000),
        dt.datetime(2026, 12, 20, 15, 0),
    ]
    locals_ += [dt.datetime(1, 1, 1), dt.datetime(9999, 12, 31, 23, 59, 59, 999999)]
    times = [dt.time(0, 0), dt.time(7, 33, 38), dt.time(23, 59, 59), dt.time(12, 0, 0, 500000)]
    cases = []  # (oracle argument, the port's stand-in)
    for wall in walls:
        cases.append((f"timestamp:{millis(wall)}", wall))
        cases.append((f"utilDate:{millis(wall)}", wall))
        cases.append((f"sqldate:{millis(wall)}", wall.date()))
    for moment in locals_:
        micro = moment.microsecond
        cases.append(
            (
                f"localDateTime:{moment.year},{moment.month},{moment.day},{moment.hour},{moment.minute},{moment.second},{micro * 1000}",
                jdbc_types.LocalDateTime(moment),
            )
        )
    for time in times:
        # java.sql.Time(long) takes an instant: the same time of day is eight hours earlier
        day_millis = (time.hour * 60 + time.minute) * 60000 + time.second * 1000
        cases.append(
            (f"time:{day_millis - 8 * 3600000}", jdbc_types.SqlTime(time.hour, time.minute, time.second))
        )
    recorded = java(compiled, *[argument for argument, _ in cases])
    assert [jackson.dumps({"v": value}) for _, value in cases] == recorded
