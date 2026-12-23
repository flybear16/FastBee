"""Tokens must be JJWT 0.9.1's tokens: the same bytes when signed, the same verdicts and messages when parsed.

The oracle is a tiny Java program run with the local JDK 8 and the jjwt and Jackson jars FastBee
bundles (jjwt 0.9.1, Jackson 2.12.7.1, taken from the local Maven repository).
"""

import base64
import hashlib
import hmac
import json
import re
import subprocess
import time
from pathlib import Path

import pytest

from fastbee.security import jwt
from fastbee.web.errors import JavaError

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
M2 = Path.home() / ".m2/repository"
JARS = [
    "io/jsonwebtoken/jjwt/0.9.1/jjwt-0.9.1.jar",
    "com/fasterxml/jackson/core/jackson-databind/2.12.7.1/jackson-databind-2.12.7.1.jar",
    "com/fasterxml/jackson/core/jackson-core/2.12.7/jackson-core-2.12.7.jar",
    "com/fasterxml/jackson/core/jackson-annotations/2.12.7/jackson-annotations-2.12.7.jar",
]
CLASSPATH = ":".join(str(M2 / jar) for jar in JARS)
SECRET = "abcdefghijklfastbeesmartrstuvwxyz"  # token.secret in application.yml
KEY = base64.b64decode(SECRET[:32])
UUID = "81299e25-7472-4b43-98f4-2374224b6a04"

pytestmark = pytest.mark.skipif(
    not all((M2 / jar).exists() for jar in JARS), reason="the bundled jjwt and jackson jars are not in ~/.m2"
)


@pytest.fixture(scope="session")
def compiled():
    target = ORACLE / "JwtOracle.class"
    if not target.exists() or target.stat().st_mtime < (ORACLE / "JwtOracle.java").stat().st_mtime:
        subprocess.run(
            [str(JDK / "javac"), "-cp", CLASSPATH, "-d", str(ORACLE), str(ORACLE / "JwtOracle.java")],
            check=True,
        )


def java(compiled, mode: str, *args: str, stdin: str = "") -> list[str]:
    run = subprocess.run(
        [
            str(JDK / "java"),
            "-Duser.timezone=Asia/Shanghai",
            "-cp",
            CLASSPATH + ":" + str(ORACLE),
            "JwtOracle",
            mode,
            *args,
        ],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line.replace("java.lang.", "") for line in run.stdout.splitlines()]


def printable(text: str) -> str:
    return "".join(
        char if ord(char) >= 0x20 and ord(char) != 0x7F else f"\\u{ord(char):04x}" for char in text
    )


def failure(error) -> str:
    """The line the oracle prints for a rejected value: the class, then getMessage(), which may be null."""
    name = getattr(error, "java_class", "RuntimeException").removeprefix("java.lang.")
    message = getattr(error, "message", None)
    return printable(f"!{name}: {message if message is not None else 'null'}")


SECRETS = [
    SECRET,
    "abcdefghijklmnopqrstuvwxyz123456",
    "abcdefghijklmnopqrstuvwxyz1234",
    "a",
    "ab",
    "abc",
    "abcd",
    "abcde",
    "abcdef",
    "abcdefg",
    "abcdefgh",
    "abc=",
    "ab==",
    "ab=cd",
    "ab cd",
    "ab\tcd",
    "ab-cd",
    "ab_cd",
    "ab!cd",
    "",
    "====",
    "=A",
    "A===",
    "abcd=",
    "abcd==",
    "abcdA",
    "ab=cd=",
    "a=bc",
    "abcde=f",
    "abcd===",
    "abcd====",
    "ab==cd",
    "==",
    "===",
    "=",
    "====ab",
    "ab\u00e9cd",
    "secret with spaces",
    "AP8=",
    "QQ==",
    "AAAB",
    "AAAA",
    "/+/+",
    "++//",
    "abcde-",
    "0123456789abcdef0123456789abcdef0123",
    "Zm9vYmFy",
    "Zm9vYmFy==",
]


def test_signing_key_is_jjwts_lenient_base64(compiled):
    expected = java(compiled, "key", stdin="\n".join(SECRETS))

    def key_line(secret: str) -> str:
        try:
            key = jwt.lenient_base64(secret)
        except (JavaError, jwt.JwtError) as error:
            return failure(error)
        return f"{len(key)} {key.hex()}"

    assert [key_line(secret) for secret in SECRETS] == expected
    assert jwt.signing_key(SECRET).hex() == "69b71d79f8218a39257dab2d6de7ac99aaedaecb6ebf0c72"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def text_of(value) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode()
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def token(header, payload, alg: str = "sha512", key: bytes = KEY) -> str:
    head, body = b64(text_of(header)), b64(text_of(payload))
    return f"{head}.{body}.{b64(hmac.new(key, f'{head}.{body}'.encode(), getattr(hashlib, alg)).digest())}"


def malformed() -> list[str]:
    header, claims, now = {"alg": "HS512"}, {"sub": "admin", "login_user_key": "x"}, int(time.time())
    good = token(header, claims)
    head, body, digest = good.split(".")
    other_body = b64(b'{"sub":"a","login_user_key":"y"}')
    return [
        "",
        " ",
        "a.b",
        "a.b.c.d",
        "a.b.c",
        good,
        token({"alg": "HS256"}, claims, "sha256"),
        token({"alg": "HS384"}, claims, "sha384"),
        token({"alg": "HS256"}, claims, "sha512"),
        token(header, claims, "sha512", b"other"),
        token({}, claims),
        token({"alg": "none"}, claims),
        token({"alg": "RS256"}, claims),
        token({"alg": "ES256"}, claims),
        token({"alg": "HS999"}, claims),
        token({"alg": "hs512"}, claims),
        token(header, []),
        token(header, "string"),
        token(header, 5),
        token(header, b'{"sub":"admin",'),
        token("plain text header", claims),
        token(header, b"\xff\xfe"),
        token(header, {"exp": now - 3600, "sub": "a", "login_user_key": "x"}),
        token(header, {"exp": now + 3600, "sub": "a", "login_user_key": "x"}),
        token(header, {"nbf": now + 3600, "sub": "a", "login_user_key": "x"}),
        token(header, {"nbf": now - 3600, "sub": "a", "login_user_key": "x"}),
        token(header, {"exp": "2020-01-01T00:00:00+08:00", "login_user_key": "x"}),
        token(header, {"exp": "1600000000000", "login_user_key": "x"}),
        token(header, {"exp": 1600000000.5, "login_user_key": "x"}),
        token(header, {"exp": 1.5e9, "login_user_key": "x"}),
        token(header, {"exp": 1e19, "login_user_key": "x"}),
        token(header, {"exp": -5, "login_user_key": "x"}),
        token(header, {"exp": True, "login_user_key": "x"}),
        token(header, {"exp": [], "login_user_key": "x"}),
        token(header, {"nbf": {}, "login_user_key": "x"}),
        token(header, {"exp": "1.5", "login_user_key": "x"}),
        token(header, {"exp": None, "login_user_key": "x"}),
        token(header, {"exp": 0, "login_user_key": "x"}),
        token(header, {"sub": "张三", "login_user_key": "x"}),
        token(header, {"sub": 'a"b\\c\td', "login_user_key": "x"}),
        token(header, {"sub": "admin", "login_user_key": 5}),
        token(header, {"sub": "admin", "login_user_key": None}),
        token(header, {"login_user_key": "x"}),
        token(header, claims, key=jwt.signing_key(SECRET[:17])),
        good[:60] + "A" + good[61:],
        good.replace(".", "..", 1),
        f"{good}.",
        good[:-2] + "==",
        f"{head}.{body}.",
        f".{body}.{digest}",
        f"{head}.{other_body}.{b64(hmac.new(KEY, f'{head}.{other_body}'.encode(), hashlib.sha512).digest())}",
        f"{b64(b'{}')}.{body}.",
        f"{b64(b'{"alg":"none"}')}.{body}.",
        f"{b64(b'{"alg":"RS256"}')}.{body}.",
        f"{b64(b'{"alg":"HS512"}')}.{b64(b'[]')}.",
    ]


def claim_text(value) -> str:
    from fastbee.web.jackson import java_double

    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return java_double(value)
    return str(value)


def verdict(tok: str) -> str:
    try:
        claims = jwt.parse_token(tok, SECRET)
    except (JavaError, jwt.JwtError) as error:
        return failure(error)
    return printable("{" + ", ".join(f"{key}={claim_text(value)}" for key, value in claims.items()) + "}")


def sign(secret: str, name: str) -> str:
    try:
        return jwt.create_token({"login_user_key": UUID, "sub": name}, secret)
    except (JavaError, jwt.JwtError) as error:
        return failure(error)


def test_tokens_are_signed_as_jjwt_signs_them(compiled):
    pairs = [
        (SECRET, "admin"),
        ("abc=", "y"),
        ("Zm9vYmFy", "张三"),
        ("secret with spaces", 'q"uote\\back'),
        ("a=bc", "a"),
        ("ab", "x"),
    ]
    signed = java(compiled, "sign", stdin="\n".join(f"{secret}\t{UUID}\t{name}" for secret, name in pairs))
    assert [sign(secret, name) for secret, name in pairs] == signed


def test_tokens_are_rejected_as_jjwt_rejects_them(compiled):
    tokens = malformed()
    mine = [verdict(tok) for tok in tokens]
    theirs = java(compiled, "verify", SECRET, stdin="\n".join(tokens))
    volatile = re.compile(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ, a difference of \d+ milliseconds"
    )  # the two programs run at different instants
    for tok, a, b in zip(tokens, mine, theirs):
        assert volatile.sub("<t>", a) == volatile.sub("<t>", b), tok


def test_the_recorded_java_token_verifies():
    recorded = (
        (Path(__file__).parent / "fixtures/session/oracle_token.txt").read_text().strip()
    )  # signed by the Java backend
    assert jwt.parse_token(recorded, SECRET) == {"sub": "admin", "login_user_key": UUID}
