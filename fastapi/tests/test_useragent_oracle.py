"""Login logs must carry the browser and OS names UserAgentUtils 1.21 reports: the same names the
Java backend writes into sys_logininfor.browser/os for every User-Agent header.

The oracle is a tiny Java program run with the local JDK 8 and the UserAgentUtils jar from the
local Maven repository; a line of exactly NULL stands for a null header.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from fastbee.useragent import parse_user_agent_string

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
M2 = Path.home() / ".m2/repository"
JAR = M2 / "eu/bitwalker/UserAgentUtils/1.21/UserAgentUtils-1.21.jar"
CLASSPATH = ":".join([str(JAR), str(ORACLE)])
CORPUS = Path(__file__).parent / "fixtures/useragent/corpus.txt"

pytestmark = pytest.mark.skipif(
    not (JAR.exists() and JDK.exists()), reason="the UserAgentUtils jar or JDK 8 is missing"
)


@pytest.fixture(scope="session")
def compiled():
    target = ORACLE / "UserAgentOracle.class"
    if not target.exists() or target.stat().st_mtime < (ORACLE / "UserAgentOracle.java").stat().st_mtime:
        subprocess.run(
            [str(JDK / "javac"), "-cp", str(JAR), "-d", str(ORACLE), str(ORACLE / "UserAgentOracle.java")],
            check=True,
        )


def java(compiled, stdin: str) -> list[str]:
    run = subprocess.run(
        [str(JDK / "java"), "-cp", CLASSPATH, "UserAgentOracle"],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.splitlines()


def corpus() -> list[str]:
    lines = CORPUS.read_text(encoding="utf-8").split("\n")
    assert lines[-1] == "", "the corpus file must end with a newline"
    return lines[:-1]


def names(ua: str | None) -> str:
    parsed = parse_user_agent_string(ua)
    return f"{parsed.browser.name}\t{parsed.operatingSystem.name}"


def test_corpus_is_wellformed():
    lines = corpus()
    assert len(lines) >= 250, f"the corpus must hold at least 250 strings, has {len(lines)}"
    assert len(lines) == len(set(lines)), "the corpus strings must be distinct"
    for line in lines:
        assert line != "", "blank lines are forbidden (an empty header is covered by a direct test)"
        assert "\t" not in line and "\r" not in line, repr(line)


def test_browser_and_os_names_equal_the_jar(compiled):
    lines = corpus()
    theirs = java(compiled, "\n".join(lines) + "\n")
    assert len(theirs) == len(lines)
    mine = [names(None if line == "NULL" else line) for line in lines]
    differences = [
        f"{line!r}: python {m!r} != java {t!r}" for line, m, t in zip(lines, mine, theirs) if m != t
    ]
    assert not differences, f"{len(differences)} of {len(lines)} differ:\n" + "\n".join(differences)


def test_null_and_empty_string_are_unknown_as_the_jar_says(compiled):
    theirs = java(compiled, "NULL\n\n")
    theirs_null, theirs_empty = theirs[0].split("\t"), theirs[1].split("\t")
    parsed_null, parsed_empty = parse_user_agent_string(None), parse_user_agent_string("")
    assert (parsed_null.browser.name, parsed_null.operatingSystem.name) == ("Unknown", "Unknown")
    assert (parsed_empty.browser.name, parsed_empty.operatingSystem.name) == ("Unknown", "Unknown")
    assert names(None) == theirs[0] == "Unknown\tUnknown"
    assert names("") == theirs[1] == "Unknown\tUnknown"
    assert theirs_null == theirs_empty


def test_generated_rules_are_current():
    run = subprocess.run(
        [sys.executable, str(ORACLE.parent.parent / "tools/gen_useragent_rules.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr
