"""IpUtils must answer exactly like the compiled fastbee-common (its own switch logic, its regexes,
commons-lang3's isBlank): both sides are fed the same inputs.
"""

import base64
import subprocess
from pathlib import Path

import pytest

from fastbee.app.common.utils.ip import ip_utils
from fastbee.web.errors import JavaError
from fastbee.web.text import java_str

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
COMMON = ROOT.parent / "springboot/fastbee-common/target/classes"

pytestmark = pytest.mark.skipif(
    not LIB.exists() or not (COMMON / "com/fastbee/common/utils/ip/IpUtils.class").exists(),
    reason="the built Java backend (or its extracted jars) is missing",
)

METHODS = {
    "internal": (ip_utils.internalIp, 1),
    "numeric": (ip_utils.textToNumericFormatV4, 1),
    "multi": (ip_utils.getMultistageReverseProxyIp, 1),
    "matched": (ip_utils.isMatchedIp, 2),
    "isip": (ip_utils.isIP, 1),
    "wildcard": (ip_utils.isIpWildCard, 1),
    "segment": (ip_utils.isIPSegment, 1),
}


@pytest.fixture(scope="session")
def classpath():
    target = ORACLE / "IpUtilsOracle.class"
    libs = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar"))) + ":" + str(COMMON)
    if not target.exists() or target.stat().st_mtime < (ORACLE / "IpUtilsOracle.java").stat().st_mtime:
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
                str(ORACLE / "IpUtilsOracle.java"),
            ],
            check=True,
        )
    return libs + ":" + str(ORACLE)


def b64(text: str | None) -> str:
    return "-" if text is None else base64.b64encode(text.encode()).decode()


def java_text(value) -> str:
    """What Java prints for the result: a byte[] as [1, 2, ...] with unsigned bytes here, a String as is."""
    if value is None:
        return "null"
    if isinstance(value, list):  # Arrays.toString(byte[]): Java prints its signed bytes
        return "[" + ", ".join(str(item - 256 if item > 127 else item) for item in value) + "]"
    return str(value).lower() if isinstance(value, bool) else value


def run(case: tuple) -> str:
    mode, args = case[0], [case[1]] + ([case[2]] if case[0] == "matched" else [])
    try:
        return java_text(METHODS[mode][0](*args))
    except JavaError as error:
        return f"{error.java_class}: {java_str(error.message)}"


def test_all_methods_against_the_jar(classpath):
    ips = [
        "192.168.1.1",
        "172.16.0.1",
        "172.31.255.255",
        "172.168.5.5",
        "172.32.0.1",
        "172.15.0.1",
        "10.1.1.1",
        "11.0.0.1",
        "127.0.0.1",
        "127.0.0.2",
        "::1",
        "0:0:0:0:0:0:0:1",
        "localhost",
        "",
        "8.8.8.8",
        "192.169.0.1",
        "192.168.0.0",
        "192.167.255.255",
        "010.1.1.1",
        "10.1.1.1 ",
        " 10.1.1.1",
        "1.1",
        "1.1.1",
        "2130706433",
        "1.16777215",
        "16909060",
        "4294967295",
        "4294967296",
        "-1",
        "+1.2.3.4",
        "1.2.3.-4",
        "1..2.3",
        "a.b.c.d",
        "1.2.3.04",
        "1.2.3.0x4",
        "999",
        "65535",
        "65536",
        "16777216",
        "1.2.3",
        "1.2.3.4.5",
        "  ",
        "\t1.2.3.4",
        "1.2.3.4\n",
        "１.２.３.４",
    ]
    cases = [("internal", ip, None) for ip in ips + [None]] + [("numeric", text, None) for text in ips]
    multis = [
        "1.1.1.1, 2.2.2.2",
        "unknown, 5.5.5.5",
        "UNKNOWN,unknown",
        ",1.1.1.1",
        " , , 3.3.3.3",
        " a , b ",
        "a" * 300,
        "x" * 255 + ",y",
        "",
        ",",
        ",x",
        "1,2,3",
        "unknown,unknown,1.1.1.1",
        "\tunknown\t,2.2.2.2",
        None,
    ]
    cases += [("multi", text, None) for text in multis]
    filters = [
        "192.168.1.1;10.*.*.*;192.168.2.1-192.168.2.9",
        "192.168.2.1-192.168.2.9",
        "10.*.*.*",
        "*",
        "*.*.*.*",
        "192.168.1.1-192.168.1.1",
        "",
        ";",
        "1.1.1.1;",
        "1.1.1.1-1.1.1.2;2.*.*.*",
        " 1.1.1.1 ",
        "10.1.1.1-10.1.1.5",
    ]
    targets = [
        "192.168.1.1",
        "192.168.1.2",
        "10.9.9.9",
        "11.9.9.9",
        "192.168.2.5",
        "192.168.2.10",
        "1.1.1.1",
        "2.3.4.5",
        "10.1.1.3",
        "",
    ]
    cases += [("matched", f, ip) for f in filters for ip in targets] + [
        ("matched", None, "1.1.1.1"),
        ("matched", "1.1.1.1", None),
    ]
    cases += (
        [("isip", text, None) for text in ips + filters]
        + [("wildcard", text, None) for text in ips + filters]
        + [("segment", text, None) for text in ips + filters]
    )
    lines = [" ".join([mode, b64(a)] + ([b64(b)] if b is not None else [])) for mode, a, b in cases]
    result = subprocess.run(
        [str(JDK / "java"), "-cp", classpath, "IpUtilsOracle"],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    expected = result.stdout.splitlines()
    assert len(expected) == len(cases)
    mine = [run(case) for case in cases]
    differences = [(case, got, want) for case, got, want in zip(cases, mine, expected) if got != want]
    assert not differences, differences[:10]
