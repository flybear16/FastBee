"""The JSON reader must build what Jackson 2.12 builds on the Spring MVC side, and fail with the text
Spring hands GlobalExceptionHandler.

The oracle is tests/oracle/JsonReaderOracle.java, run with the local JDK 8 on the FastBee classes and
the jars of the built backend: it builds the ObjectMapper Boot gives Spring MVC and wraps the body
the way the message converter does.  Every case of tests/fixtures/jackson_reader/corpus.txt (written
by tools/gen_reader_corpus.py) goes through both; a success is compared after the Java side re-serializes
its value with the same mapper, a failure by its final message.

Two things the port cannot hold are accepted by ``agrees``: a LocalDateTime keeps microseconds, and
an instant outside the years 1..9999 of the proleptic Gregorian calendar is refused as UnsupportedValue.
"""

from __future__ import annotations

import base64
import datetime as dt
import re
import subprocess
from pathlib import Path

import pytest

from fastbee.web import jackson, jtime
from fastbee.web.errors import JsonBodyError
from fastbee.web.jackson_reader import read_value

ROOT = Path(__file__).resolve().parent.parent
JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
CORPUS = Path(__file__).parent / "fixtures" / "jackson_reader" / "corpus.txt"
LIBS = ROOT / ".run" / "bootjar" / "BOOT-INF" / "lib"

pytestmark = pytest.mark.skipif(
    not ((JDK / "java").exists() and CORPUS.exists() and LIBS.exists()),
    reason="needs JDK 8, the corpus and the backend's jars (.run/bootjar)",
)

SOURCE = ORACLE / "JsonReaderOracle.java"
COMPILED = ORACLE / "JsonReaderOracle.class"


def ensure_compiled() -> None:
    """Compile the harness when it is missing or older than its source."""
    if COMPILED.exists() and COMPILED.stat().st_mtime >= SOURCE.stat().st_mtime:
        return
    classes = sorted((ROOT.parent / "springboot").glob("**/target/classes"))
    subprocess.run(
        [
            str(JDK / "javac"),
            "-encoding",
            "UTF-8",
            "-cp",
            ":".join([*(str(path) for path in classes), f"{LIBS}/*"]),
            "-d",
            str(ORACLE),
            str(SOURCE),
        ],
        check=True,
        capture_output=True,
    )


if (JDK / "java").exists() and LIBS.exists():
    try:
        ensure_compiled()
    except (subprocess.CalledProcessError, OSError):
        pass  # reported by the skip condition


def classpath() -> str:
    classes = sorted((ROOT.parent / "springboot").glob("**/target/classes"))
    return ":".join([str(ORACLE), *(str(path) for path in classes), f"{LIBS}/*"])


def cases() -> list[tuple[str, str]]:
    out = []
    for line in CORPUS.read_text(encoding="utf-8").splitlines():
        spec, _, encoded = line.partition("\t")
        out.append((spec, "" if encoded == "-" else base64.b64decode(encoded).decode("utf-8")))
    return out


def oracle(all_cases: list[tuple[str, str]]) -> list[str]:
    stdin = "".join(
        f"{spec}\t{'-' if body == '' else base64.b64encode(body.encode('utf-8')).decode()}\n"
        for spec, body in all_cases
    )
    run = subprocess.run(
        [str(JDK / "java"), "-cp", classpath(), "JsonReaderOracle"],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    lines = run.stdout.splitlines()
    assert len(lines) == len(all_cases), (
        f"the oracle answered {len(lines)} of {len(all_cases)} cases: {run.stderr[-500:]}"
    )
    return lines


def ours(spec: str, body: str) -> str:
    try:
        value = read_value(body, spec)
    except JsonBodyError as error:
        return "EX " + error.message.replace("\n", "\\n")
    except jtime.JTimeError as error:  # escapes the converter at the root, as a RuntimeException would
        return "HARNESS java.time.DateTimeException: " + error.args[0]
    except Exception as error:  # a crash in the reader, reported as the difference it is
        return f"PYERR {type(error).__name__}: {error}"
    try:
        if spec in ("LocalDateTime", "java.time.LocalDateTime") and isinstance(value, dt.datetime):
            value = jackson.iso_local(value)
        return "OK " + jackson.dumps(value)
    except Exception as error:
        return f"PYERR serializing {value!r}: {type(error).__name__}: {error}"


_DATE_TEXT = re.compile(r"(?<![\w+-])([+-]?\d+)-(\d\d)-(\d\d)T\d\d:\d\d:\d\d\.\d{3}(?:Z|[+-]\d\d:\d\d)")
_LOCAL_TEXT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(?![+-]\d\d:\d\d)")
# a LocalDateTime text of a year datetime cannot hold: java.time prints such a year with a sign
_LOCAL_OUTER = re.compile(r'"(?:[+-]\d+|0000)-\d\d-\d\dT')


def beyond_python(text: str) -> bool:
    """Whether a serialized value holds a Date that names an instant outside the years 1..9999 of
    the proleptic Gregorian calendar, which no datetime can hold.  Jackson prints such a Date with
    a signed year, or, for the two days before 0001-01-01, with the Julian calendar's fields
    0001-01-01 and 0001-01-02."""
    if _LOCAL_OUTER.search(text):
        return True
    for found in _DATE_TEXT.finditer(text):
        year = int(found[1])
        if not 1 <= year <= 9999 or jackson.ordinal(year, int(found[2]), int(found[3]), julian=True) < 1:
            return True
    return False


def to_micros(text: str) -> str:
    """Jackson's LocalDateTime text with its fraction cut to microseconds."""

    def cut(found: re.Match) -> str:
        if not found[1]:
            return found[0]
        micros = int(found[1][1:7].ljust(6, "0"))
        return found[0][: -len(found[1])] + ("" if not micros else f"{micros:06d}".rstrip("0"))

    return _LOCAL_TEXT.sub(cut, text)


def agrees(theirs: str, mine: str) -> bool:
    """Whether the port's answer stands for the oracle's."""
    if mine == theirs or to_micros(mine) == to_micros(theirs):
        return True
    if not (theirs.startswith("OK ") and beyond_python(theirs)):
        return False
    return mine.startswith("PYERR UnsupportedValue") or "date outside the years 1..9999" in mine


def test_the_corpus_matches_the_jackson_reader():
    all_cases = cases()
    expected = oracle(all_cases)
    wrong = []
    for (spec, body), theirs in zip(all_cases, expected):
        mine = ours(spec, body)
        if not agrees(theirs, mine):
            wrong.append((spec, body, theirs, mine))
    for spec, body, theirs, mine in wrong[:40]:
        print(f"\n--- {spec} {body!r}\n  java: {theirs[:700]}\n  ours: {mine[:700]}")
    assert not wrong, f"{len(wrong)} of {len(all_cases)} cases differ"
