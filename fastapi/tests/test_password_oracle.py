"""Passwords go through Spring Security 5.7.12's BCryptPasswordEncoder in the Java backend.

The oracle is that jar run on the local JDK 8.  Both encoders are checked against each other's
hashes, and the verdicts for broken input are compared line by line.
"""

import base64
import subprocess
from pathlib import Path

import pytest

from fastbee.app.common.utils.security_utils import encryptPassword, matchesPassword
from fastbee.web.errors import JavaError

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
M2 = Path.home() / ".m2/repository"
JARS = [
    "org/springframework/security/spring-security-crypto/5.7.12/spring-security-crypto-5.7.12.jar",
    "org/springframework/spring-jcl/5.3.27/spring-jcl-5.3.27.jar",
]
CLASSPATH = ":".join(str(M2 / jar) for jar in JARS)

KNOWN = "$2a$10$7JB720yubVSZvUI0rEqK/.VqGOZTH.ulu33dHOiBE8ByOhJIrdAu2"  # admin123, the hash RuoYi ships
LONG = "a" * 72
pytestmark = pytest.mark.skipif(
    not (JDK / "java").exists() or not all((M2 / jar).exists() for jar in JARS),
    reason="JDK 8 or the Spring Security jar is missing",
)


@pytest.fixture(scope="session")
def compiled():
    target = ORACLE / "BcryptOracle.class"
    if not target.exists() or target.stat().st_mtime < (ORACLE / "BcryptOracle.java").stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-cp",
                CLASSPATH,
                "-d",
                str(ORACLE),
                str(ORACLE / "BcryptOracle.java"),
            ],
            check=True,
        )
    return CLASSPATH + ":" + str(ORACLE)


def b64(text: str | None) -> str:
    return "-" if text is None else base64.b64encode(text.encode()).decode()


def java(compiled, *cases: tuple) -> list[str]:
    """ENCODE <password> or MATCH <password> <hash>; each password is base64 on the wire."""
    lines = [" ".join([case[0], b64(case[1])] + ([b64(case[2])] if len(case) > 2 else [])) for case in cases]
    run = subprocess.run(
        [str(JDK / "java"), "-cp", compiled, "BcryptOracle"],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.splitlines()


def python(case: tuple) -> str:
    if case[0] == "ENCODE":
        return encryptPassword(case[1])
    try:
        return str(matchesPassword(case[1], case[2])).lower()
    except JavaError as error:
        return f"{error.java_class}: {error.message}"


def test_hash_shape_and_known_vector():
    for password in ("admin123", "", "密码" * 20, "a" * 73):
        hash_ = encryptPassword(password)
        assert hash_[:7] == "$2a$10$" and len(hash_) == 60
    assert matchesPassword("admin123", KNOWN)
    assert not matchesPassword("admin124", KNOWN)


def test_verdicts_match_spring(compiled):
    cases = [
        ("MATCH", "admin123", KNOWN),
        ("MATCH", "admin124", KNOWN),
        ("MATCH", "admin123", KNOWN.replace("$2a$", "$2y$", 1)),
        ("MATCH", "admin123", KNOWN.replace("$2a$", "$2b$", 1)),
        ("MATCH", "admin123", KNOWN.replace("$2a$", "$2$", 1)),
        ("MATCH", "", KNOWN.replace("$2a$", "$2$", 1)),
        ("MATCH", "admin123", KNOWN.replace("$2a$", "$2x$", 1)),
        ("MATCH", "x" * 73, KNOWN),
        ("MATCH", "admin123", KNOWN[:6] + "99" + KNOWN[8:]),
        ("MATCH", "x", ""),
        ("MATCH", "x", None),
        ("MATCH", "x", "x"),
        ("MATCH", "x", KNOWN[:-1]),
        ("MATCH", "x", KNOWN + "!"),
        ("MATCH", "x", "$2a$0$" + KNOWN[7:]),
        ("MATCH", "x", " $2a$10$" + KNOWN[7:]),
        ("MATCH", None, KNOWN),
        ("MATCH", None, None),
        ("MATCH", "", KNOWN),
        ("MATCH", "密码", KNOWN),
        ("MATCH", "admin123 ", KNOWN),
        ("MATCH", " admin123", KNOWN),
    ]
    assert [python(case) for case in cases] == java(compiled, *cases)


def test_long_passwords_are_cut_at_72_bytes(compiled):
    java_hash = java(compiled, ("ENCODE", LONG, None))[0]
    cases = [
        ("MATCH", LONG + "b", java_hash),
        ("MATCH", LONG + "b" * 500, java_hash),
        ("MATCH", "b" * 72, java_hash),
    ]
    assert java(compiled, *cases) == ["true", "true", "false"]
    assert [python(case) for case in cases] == ["true", "true", "false"]


def test_each_side_accepts_the_other_sides_hash(compiled):
    for password in ("admin123", "P@ssw0rd!", "密码123", LONG + "tail"):
        java_hash = java(compiled, ("ENCODE", password, None))[0]
        cut = len(password.encode()) >= 72  # the 72-byte cut makes a longer password the same one
        assert matchesPassword(password, java_hash)
        assert matchesPassword(password + "x", java_hash) is cut
        mine = encryptPassword(password)
        assert java(compiled, ("MATCH", password, mine), ("MATCH", password + "x", mine)) == [
            "true",
            "true" if cut else "false",
        ]
