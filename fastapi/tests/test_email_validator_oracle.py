"""Hibernate Validator 6.2.5's @Email, the rule behind SysDept.email, compared with the jar.

AbstractEmailValidator splits the text at its last @, matches the local part against its pattern
and the domain through DomainNameUtil after java.net.IDN.toASCII.  The oracle validates a bean
with one @Email field for each input; both sides read the same strings.
"""

import base64
import random
import subprocess
from pathlib import Path

import pytest

from fastbee.web import validation

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"

ADDRESSES = [
    "",
    " ",
    "a",
    "@",
    "@b",
    "a@",
    "a@b",
    "a@b.com",
    "a@b.c",
    "a@b..com",
    "a@.com",
    "a@com.",
    "a@@b.com",
    "a@b@c",
    "@a@b",
    "not-an-email",
    "user.name+tag@example.co.uk",
    "USER@EXAMPLE.COM",
    "user@EXAMPLE",
    "user@exa_mple.com",
    "user@ex-ample.com",
    "user@-example.com",
    "user@example-.com",
    "user@-example",
    "user@example-",
    "us-er@example.com",
    "u.s.e.r@example.com",
    ".user@example.com",
    "user.@example.com",
    "us..er@example.com",
    "user!#$%&'*+/=?^_`{|}~-@example.com",
    'u"ser@example.com',
    '"quoted local"@example.com',
    '"quoted"@example.com',
    '""@example.com',
    '"a\\"b"@example.com',
    '"a\\\\b"@example.com',
    '"a b"@example.com',
    'a"b"@example.com',
    '"a"@b.c',
    '"a"."b"@example.com',
    '"a"x"@example.com',
    "a@",
    "a" * 64 + "@b.com",
    "a" * 65 + "@b.com",
    "a@" + "b" * 63 + ".com",
    "a@" + "b" * 64 + ".com",
    "a@" + "b" * 250 + ".com",
    "a@" + "b" * 251 + ".com",
    "a@" + "b." * 100 + "com",
    "a@1.2.3.4",
    "a@[1.2.3.4]",
    "a@[1.2.3]",
    "a@[1.2.3.4.5]",
    "a@[999.1.1.1]",
    "a@[IPv6:::1]",
    "a@[IPv6:2001:db8::1]",
    "a@[IPv6:1:2:3:4:5:6:7]",
    "a@[IPv6:1:2:3:4:5:6:7:8]",
    "a@[IPv6:::]",
    "a@[IPv6:fe80::1%eth0]",
    "a@[ipv6:::1]",
    "a@[IPv6:::ffff:1.2.3.4]",
    "a@[IPv6]",
    "a@[]",
    "a@[1.2.3.4",
    "a@1.2.3.4]",
    "a@bücher.de",
    "a@BÜCHER.DE",
    "a@例子.中国",
    "a@例.中国",
    "a@\u4f8b\u5b50.\u4e2d\u56fd",
    "a@xn--fiqs8s.xn--fiqz9e",
    "a@xn--bcher-kua.example",
    "a@\u00e9.com",
    "a@é.com",
    "a@c\u00a0a.com",
    "a@ca\u00afr.com",
    "a@ex\u00a0ample.com",
    "a@例\u00ad子.com",
    "a@­.com",
    "a@　.com",
    "a@\u034f.com",
    "a@x\u200by.com",
    "a@ex ample.com",
    "a@tab\t.com",
    "a@exa\nmple.com",
    "a@exa\u0000mple.com",
    "a@exa\u007fmple.com",
    "a@exa\u0080mple.com",
    "a@exa\u009fmple.com",
    "a@exa\ufffemple.com",
    "a@exa\uffffmple.com",
    "a@exa\U0010ffffmple.com",
    "a@\u0644\u0639\u0631\u0628\u064a.example",
    "a@עברית.example",
    "a@عربى.com",
    "a@xn--",
    "a@xn--a",
    "a@xn--a-",
    "a@xn---",
    "a@ab--cd.com",
    "a@exa_ple.com",
    "a@ex!ample.com",
    "a@ex#ample.com",
    "a@ex$ample.com",
    "a@ex%ample.com",
    "a@ex&ample.com",
    "a@ex'ample.com",
    "a@ex(ample).com",
    "a@ex*ample.com",
    "a@ex+ample.com",
    "a@ex,ample.com",
    "a@ex=ample.com",
    "a@ex?ample.com",
    "a@ex^ample.com",
    "a@ex`ample.com",
    "a@ex{ample}.com",
    "a@ex|ample.com",
    "a@ex~ample.com",
    'a@ex"ample.com',
    "a@ex/ample.com",
    "a@ex\\ample.com",
    "a@ex]ample.com",
    "a@ex[ample.com",
    "a@ex:ample.com",
    "a@ex;ample.com",
    "a@ex<ample.com",
    "a@ex>ample.com",
    "a@1",
    "a@123",
    "a@1.2",
    "a@a.b.c.d.e.f.g.h.i.j.k.l.m.n.o.p.q.r.s.t.u.v.w.x.y.z",
    "a@ß.com",
    "a@ﬀ.com",
    "a@İ.com",
    "a@ı.com",
    "a@K.com",
    "user@[IPv6:1::2:3:4:5:6:7]",
    "user@[IPv6:1:2:3:4:5:6::]",
    "user@[IPv6:1:2:3:4:5::7:8]",
    "user@[IPv6:1::7:8]",
    "user@[IPv6:1:2:3:4:5::8]",
    "user@[IPv6:1:2:3::8]",
    "user@[IPv6:1:2::8]",
    "user@[IPv6:1::8]",
    "user@[IPv6::8]",
    "user@[IPv6:1:2:3:4:5:6:1.2.3.4]",
    "user@[IPv6:1:2:3:4:5::1.2.3.4]",
    "user@[IPv6:1:2:3:4::1.2.3.4]",
    "user@[IPv6:1:2:3::1.2.3.4]",
    "user@[IPv6:1:2::1.2.3.4]",
    "user@[IPv6:1::1.2.3.4]",
    "user@[IPv6::1.2.3.4]",
    "user@[IPv6:::1.2.3.4]",
    "user@[IPv6:::ffff:1.2.3.4]",
    "user@[IPv6::ffff:1.2.3.4]",
    "user@[IPv6:fe80::]",
    "user@[IPv6:fe80::1]",
    "user@[IPv6:fe80::1%]",
    "user@[IPv6:fe80::1%eth0]",
    "user@[IPv6:fe80::1%1]",
    "user@[IPv6:FE80::1%E]",
    "user@[IPv6:fe80:0:0:0:0:0:0:1%eth0]",
    "user@[IPv6:fe80:0:0:0:0:0:1:1%eth0]",
]
pytestmark = pytest.mark.skipif(
    not LIB.exists(), reason="the Java backend's extracted jars are not in .run/bootjar"
)


@pytest.fixture(scope="session")
def classpath():
    target = ORACLE / "EmailValidatorOracle.class"
    libs = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar")))
    if not target.exists() or target.stat().st_mtime < (ORACLE / "EmailValidatorOracle.java").stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-nowarn",
                "-cp",
                libs,
                "-d",
                str(ORACLE),
                str(ORACLE / "EmailValidatorOracle.java"),
            ],
            check=True,
        )
    return str(ORACLE) + ":" + libs


def test_every_address_reads_the_same(classpath):
    lines = [base64.b64encode(address.encode()).decode() or "_" for address in ADDRESSES] + ["-"]
    run = subprocess.run(
        [
            str(JDK / "java"),
            "-Duser.language=zh",
            "-Duser.country=CN",
            "-cp",
            classpath,
            "EmailValidatorOracle",
        ],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    # the logging library HV finds writes its start-up lines to the same stream
    expected = [line == "OK" for line in run.stdout.split("\n") if line in ("OK", "FAIL")]
    assert len(expected) == len(ADDRESSES) + 1
    got = [validation._email(address, {}) for address in ADDRESSES] + [validation._email(None, {})]
    differences = [
        (address, mine, theirs)
        for address, mine, theirs in zip(ADDRESSES + [None], got, expected)
        if mine != theirs
    ]
    assert not differences, differences


def test_random_addresses_read_the_same(classpath):
    """Strings pieced together from the characters that matter here: the atoms, the separators,
    the quote and the backslash, spaces in three widths and a few non-ASCII letters."""
    alphabet = list("abAB01") + [
        "@",
        ".",
        "-",
        '"',
        "\\",
        " ",
        "\u00a0",
        "\u3000",
        "\u00e9",
        "\u00fc",
        "\u4f8b",
        "[",
        "]",
        ":",
        "xn--",
        "IPv6:",
        "+",
        "_",
        "\u00ad",
    ]
    generator = random.Random(20261220)
    addresses = [
        "".join(generator.choice(alphabet) for _ in range(generator.randint(0, 9))) for _ in range(3000)
    ]
    lines = [base64.b64encode(address.encode()).decode() or "_" for address in addresses]
    run = subprocess.run(
        [
            str(JDK / "java"),
            "-Duser.language=zh",
            "-Duser.country=CN",
            "-cp",
            classpath,
            "EmailValidatorOracle",
        ],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    expected = [line == "OK" for line in run.stdout.split("\n") if line in ("OK", "FAIL")]
    assert len(expected) == len(addresses)
    differences = [
        (address, mine, theirs)
        for address, mine, theirs in zip(addresses, [validation._email(a, {}) for a in addresses], expected)
        if mine != theirs
    ]
    assert not differences, differences[:20]
