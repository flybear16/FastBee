"""HTMLFilter and EscapeUtil must answer exactly like the compiled fastbee-common: the same
base64 corpus (tests/fixtures/html/corpus.txt) feeds both the Java oracle
(tests/oracle/HtmlFilterOracle.java, modes filter | filterconf | escape | unescape | main) and
the port, and every differing input is reported decoded.
"""

import base64
import subprocess
from pathlib import Path

import pytest

from fastbee.app.common.utils.html import html_filter
from fastbee.app.common.utils.html.escape_util import clean, escape, unescape
from fastbee.web.errors import JavaError
from fastbee.web.jackson import java_hash_order
from fastbee.web.text import java_str, java_trim

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
COMMON = ROOT.parent / "springboot/fastbee-common/target/classes"
CORPUS = Path(__file__).parent / "fixtures/html/corpus.txt"

MAIN_HTML = "<script>alert(1);</script>"

pytestmark = pytest.mark.skipif(
    not LIB.exists() or not (COMMON / "com/fastbee/common/utils/html/HTMLFilter.class").exists(),
    reason="the built Java backend (or its extracted jars) is missing",
)

# the conf constructor's map: same whitelist as the default, booleans omitted, so alwaysMakeTags
# takes its true default
CONF = {
    "vAllowed": {
        "a": ["href", "target"],
        "img": ["src", "width", "height", "alt"],
        "b": [],
        "strong": [],
        "i": [],
        "em": [],
    },
    "vSelfClosingTags": ["img"],
    "vNeedClosingTags": ["a", "b", "strong", "i", "em"],
    "vDisallowed": [],
    "vAllowedProtocols": ["http", "mailto", "https"],
    "vProtocolAtts": ["src", "href"],
    "vRemoveBlanks": ["a", "b", "strong", "i", "em"],
    "vAllowedEntities": ["amp", "gt", "lt", "quot"],
}


@pytest.fixture(scope="session")
def classpath():
    target = ORACLE / "HtmlFilterOracle.class"
    libs = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar"))) + ":" + str(COMMON)
    if not target.exists() or target.stat().st_mtime < (ORACLE / "HtmlFilterOracle.java").stat().st_mtime:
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
                str(ORACLE / "HtmlFilterOracle.java"),
            ],
            check=True,
        )
    return libs + ":" + str(ORACLE)


def inputs() -> list[str]:
    return [base64.b64decode(line).decode("utf-8") for line in CORPUS.read_text("ascii").splitlines()]


def run_java(classpath, mode: str) -> list[tuple[str, bytes]]:
    """One ('OK'|'ERR', payload bytes) pair per corpus line, as the oracle prints them."""
    corpus = CORPUS.read_text("ascii")
    run = subprocess.run(
        [str(JDK / "java"), "-cp", classpath, "HtmlFilterOracle", mode],
        input=corpus,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = run.stdout.splitlines()
    assert len(lines) == len(inputs())
    parsed = []
    for line in lines:
        kind, payload = line.split(" ", 1)
        assert kind in ("OK", "ERR"), line
        parsed.append((kind, base64.b64decode(payload)))
    return parsed


def java_utf8(s: str) -> bytes:
    """String.getBytes(UTF_8): adjacent surrogate chars are one astral code point to the encoder
    and a lone surrogate becomes '?'. The ported modules keep Java's UTF-16 units as Python
    chars, so both sides compare through this."""
    out: list[str] = []
    i = 0
    while i < len(s):
        code = ord(s[i])
        if 0xD800 <= code <= 0xDBFF and i + 1 < len(s) and 0xDC00 <= ord(s[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((code - 0xD800) << 10) + (ord(s[i + 1]) - 0xDC00)))
            i += 2
        else:
            out.append("?" if 0xD800 <= code <= 0xDFFF else s[i])
            i += 1
    return "".join(out).encode("utf-8")


def mine(filter_call) -> tuple[str, bytes]:
    """('OK', utf-8 bytes) or ('ERR', 'java.lang.Class: message') like the oracle prints."""
    try:
        return "OK", java_utf8(filter_call())
    except JavaError as error:
        return "ERR", f"{error.java_class}: {java_str(error.message)}".encode()


def assert_matches_java(classpath, mode: str, calls):
    expected = run_java(classpath, mode)
    got = [mine(call) for call in calls]
    differences = [(inp, g, e) for inp, g, e in zip(inputs(), got, expected) if g != e]
    assert not differences, [(text, have, want) for text, have, want in differences[:10]]


def test_filter_matches_the_jar(classpath):
    assert_matches_java(
        classpath, "filter", [lambda text=text: html_filter.HTMLFilter().filter(text) for text in inputs()]
    )


def test_conf_filter_matches_the_jar(classpath):
    assert_matches_java(
        classpath,
        "filterconf",
        [lambda text=text: html_filter.HTMLFilter(CONF).filter(text) for text in inputs()],
    )


def test_escape_matches_the_jar(classpath):
    assert_matches_java(classpath, "escape", [lambda text=text: escape(text) for text in inputs()])


def test_unescape_matches_the_jar(classpath):
    assert_matches_java(classpath, "unescape", [lambda text=text: unescape(text) for text in inputs()])


def test_escape_unescape_round_trip():
    for text in inputs():
        back = unescape(escape(text))
        # escape answers "" for a trim-empty input (isEmpty), so only those lose the round trip
        assert java_utf8(back) == java_utf8(text) or java_trim(text) == "", repr(text)


def test_clean_is_filter():
    for text in ("hello", "<b>x</b>", MAIN_HTML, '<a href="javascript:x">c</a>', '{"title":"<b>x</b>"}'):
        assert clean(text) == html_filter.HTMLFilter().filter(text), repr(text)


def test_hand_checked():
    assert html_filter.HTMLFilter().filter("hello") == "hello"
    assert html_filter.HTMLFilter().filter("<b>x</b>") == "<b>x</b>"
    assert html_filter.HTMLFilter().filter('<img src="x.png">') == '<img src=\\"x.png\\" />'
    assert html_filter.HTMLFilter().filter("<b>unclosed") == "<b>unclosed</b>"
    assert html_filter.chr(38) == "&" and html_filter.chr(65) == "A" and html_filter.chr(0o101) == "A"
    assert html_filter.htmlSpecialChars('<a b="c">d&') == "&lt;a b=&quot;c&quot;&gt;d&amp;"
    assert escape("<b>") == "%3c%62%3e" and unescape("%3cb%3e") == "<b>"
    assert unescape("%u4E2D文") == "中文"
    # the counted tags close in HashMap bucket order: a(1), b(2), em(8), i(9), and "strong"'s
    # negative int hash spreads into b's bucket 2, where insertion order decides (JDK 8 probed)
    assert java_hash_order(["a", "b", "strong", "em", "i"]) == ["a", "b", "strong", "em", "i"]
    assert java_hash_order(["i", "em", "strong", "b", "a"]) == ["a", "strong", "b", "em", "i"]
    assert (
        html_filter.HTMLFilter().filter("<a><b><strong><em><i>")
        == "<a><b><strong><em><i></a></b></strong></em></i>"
    )


def test_clean_matches_the_main_method(classpath):
    run = subprocess.run(
        [str(JDK / "java"), "-cp", classpath, "HtmlFilterOracle", "main"],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = run.stdout.splitlines()
    assert len(lines) == 3
    assert lines[0] == "clean: " + java_utf8(clean(MAIN_HTML)).decode()
    assert lines[1] == "escape: " + escape(MAIN_HTML)
    assert lines[2] == "unescape: " + java_utf8(unescape(escape(MAIN_HTML))).decode()
