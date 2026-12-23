"""The Python port of the OWASP sanitizer does what the jar FastBee bundles does.

The oracle is tests/oracle/RichTextOracle.java, run with the local JDK 8 on the bundled jars: it
lexes, sanitizes and filters CSS with the real classes.  The corpus is the hand-written inputs of
tests/fixtures/rich_text/inputs.json and, for every mode, seeded random HTML.
"""

import json
import random
import subprocess
import tempfile
from pathlib import Path

import pytest

from fastbee.owasp import encoding, html_lexer, html_sanitizer
from fastbee.owasp._java import unicode, utf16

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / ".run/bootjar/BOOT-INF/lib"
COMMON = ROOT.parent / "springboot/fastbee-common/target/classes"
INPUTS = Path(__file__).parent / "fixtures/rich_text/inputs.json"
TEXT = html_lexer.HtmlTokenType.TEXT
UNESCAPED = html_lexer.HtmlTokenType.UNESCAPED
TAGBEGIN = html_lexer.HtmlTokenType.TAGBEGIN
ATTRNAME = html_lexer.HtmlTokenType.ATTRNAME
ATTRVALUE = html_lexer.HtmlTokenType.ATTRVALUE
TAGEND = html_lexer.HtmlTokenType.TAGEND

pytestmark = pytest.mark.skipif(
    not LIB.exists() or not (JDK / "java").exists(),
    reason="the bundled jars (extracted from the built jar) or JDK 8 are missing",
)


@pytest.fixture(scope="session")
def compiled():
    assert (COMMON / "com/fastbee/common/utils/html/RichTextSanitizer.class").exists(), (
        "build the Java backend first"
    )
    classpath = ":".join(str(jar) for jar in sorted(LIB.glob("*.jar"))) + ":" + str(COMMON)
    target = ORACLE / "RichTextOracle.class"
    if not target.exists() or target.stat().st_mtime < (ORACLE / "RichTextOracle.java").stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-nowarn",
                "-cp",
                classpath,
                "-d",
                str(ORACLE),
                str(ORACLE / "RichTextOracle.java"),
            ],
            check=True,
            capture_output=True,
        )
    return classpath + ":" + str(ORACLE)


def java(compiled, mode: str, inputs: list) -> list:
    """What the oracle prints for the inputs (a JSON array of strings, null included)."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as handle:
        json.dump(inputs, handle, ensure_ascii=True)  # a lone surrogate travels only as an escape
    try:
        run = subprocess.run(
            [str(JDK / "java"), "-cp", compiled, "org.owasp.html.RichTextOracle", mode, handle.name],
            capture_output=True,
            check=True,
        )
    finally:
        Path(handle.name).unlink()
    return _combine(json.loads(run.stdout.decode("utf-8")))


def _combine(value):
    """Jackson writes a character outside the BMP as two escapes; Python reads them as two lone
    surrogates.  Put every pair back together."""
    if isinstance(value, str):
        return value.encode("utf-16", "surrogatepass").decode("utf-16", "surrogatepass")
    if isinstance(value, list):
        return [_combine(item) for item in value]
    if isinstance(value, dict):
        return {key: _combine(item) for key, item in value.items()}
    return value


def corpus(extra: int = 800) -> list:
    written = json.loads(INPUTS.read_text("utf-8")) if INPUTS.exists() else []
    return written + random_html(extra)


TAGS = [
    "p",
    "div",
    "span",
    "b",
    "i",
    "a",
    "img",
    "br",
    "script",
    "style",
    "ul",
    "li",
    "h1",
    "font",
    "pre",
    "textarea",
    "title",
    "P",
    "IMG",
    "xmp",
    "iframe",
    "noscript",
]
ATTRS = [
    "href",
    "src",
    "alt",
    "target",
    "class",
    "style",
    "width",
    "height",
    "id",
    "onclick",
    "rel",
    "data-x",
    "HREF",
    "SRC",
    "checked",
]
VALUES = [
    "http://a.example/x?a=1&b=2",
    "https://a.example/",
    "//a.example/",
    "javascript:alert(1)",
    "/path",
    "#frag",
    "_blank",
    "_SELF",
    "ql-align-center ql-indent-2",
    "ql-script",
    "x<y",
    "a b",
    "",
    "100",
    "999999",
    "&#104;i",
    "color: red; text-align: center",
    "position: fixed",
    'a"b',
    "a'b",
    "a=b",
    "a`b",
    "{",
    "{{",
    "é中\U0001f600",
]
TEXTS = [
    "hello",
    "a & b",
    "&amp;",
    "&AMP;",
    "&#x41;",
    "&#65;",
    "&#66 ;",
    "&nope;",
    "&amp",
    "&lt;p&gt;",
    "a < b",
    "a > b",
    "\u200b",
    "{{x}}",
    "a\u0000b",
    "café",
    "中文",
    "\U0001f600",
    "x\u2028y",
    "&#0;",
    "&#x110000;",
    "&#xD800;",
    "&CounterClockwiseContourIntegral;",
    "&notit;",
    "&notin;",
    "a\u00a0b",
    "a\u00a0\u00a0b",
]
PIECES = [
    "<",
    ">",
    "</",
    "/>",
    "<!-- c -->",
    "<!doctype html>",
    "<?xml?>",
    "<% code %>",
    "<![CDATA[x]]>",
    "<!-- unterminated",
    "<!-",
    "</ b>",
    "< b>",
    "<3",
    "=",
    '"',
    "'",
    " ",
    "\t",
]


def random_html(count: int, seed: int = 20260313) -> list:
    """Seeded HTML built from the pieces that stress the lexer and the policy."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        parts = []
        for _ in range(rng.randint(1, 9)):
            roll = rng.random()
            if roll < 0.35:
                attr_text = "".join(
                    " "
                    + (rng.choice(ATTRS).lower() if rng.random() < 0.8 else rng.choice(ATTRS))
                    + rng.choice(["", "=", '="', "='", "="])
                    + rng.choice(VALUES)
                    + rng.choice(["", '"', "'"])
                    for _ in range(rng.randint(0, 3))
                )
                parts.append(f"<{rng.choice(TAGS)}{attr_text}{rng.choice(['>', '/>', '> ', '', ' x>'])}")
            elif roll < 0.55:
                parts.append(f"</{rng.choice(TAGS)}{rng.choice(['>', ' ', '', ' x>'])}")
            elif roll < 0.8:
                parts.append(rng.choice(TEXTS))
            else:
                parts.append(rng.choice(PIECES))
        out.append("".join(parts))
    return out


def tokens_of(html: str) -> list:
    """What the oracle's lex mode prints: the tokens, with text decoded and a tag's attributes."""
    html = utf16(html) if html is not None else ""
    out = []
    lexer = html_lexer.HtmlLexer(html)
    while lexer.has_next():
        token = lexer.next()
        item = [token.type.name, token.start, token.end]
        if token.type == TEXT:
            item.append(unicode(encoding.decode_html(html[token.start : token.end], False)))
        elif token.type == UNESCAPED:
            item.append(unicode(encoding.strip_banned_codeunits(html[token.start : token.end])))
        elif token.type == TAGBEGIN:
            close = html[token.start + 1] == "/"
            name = html_lexer.canonical_element_name(html[token.start + (2 if close else 1) : token.end])
            item += ["close" if close else "open", name]
            if close:
                while lexer.has_next() and lexer.next().type != TAGEND:
                    pass
            else:
                attrs: list[str] = []
                ready = True
                while lexer.has_next():
                    body = lexer.next()
                    if body.type == ATTRNAME:
                        if not ready:
                            attrs.append(attrs[-1])
                        else:
                            ready = False
                        attrs.append(html_lexer.canonical_attribute_name(html[body.start : body.end]))
                    elif body.type == ATTRVALUE:
                        attrs.append(
                            unicode(
                                encoding.decode_html(
                                    html_sanitizer.strip_quotes(html[body.start : body.end]), True
                                )
                            )
                        )
                        ready = True
                    elif body.type == TAGEND:
                        break
                if not ready:
                    attrs.append(attrs[-1])
                item.append(attrs)
        out.append(item)
    return [_to_text(value) for value in out]


def _to_text(value):
    """The lexer's UTF-16 units back as Python text, the form the oracle prints."""
    if isinstance(value, str):
        return unicode(value)
    if isinstance(value, list):
        return [_to_text(item) for item in value]
    return value


def report(inputs, expected, got) -> str:
    """Empty when everything is equal; else how many differ and the first one."""
    differing = [index for index, (a, b) in enumerate(zip(expected, got)) if a != b]
    if not differing:
        return ""
    index = differing[0]
    return (
        f"{len(differing)} of {len(inputs)} inputs differ; first {index}:\n"
        f"input:  {inputs[index]!r}\njava:   {expected[index]!r}\npython: {got[index]!r}"
    )


def test_the_lexer_matches_the_jar(compiled):
    inputs = corpus()
    expected = java(compiled, "lex", inputs)
    got = [tokens_of(html) for html in inputs]
    assert not report(inputs, expected, got), report(inputs, expected, got)


def test_sanitizing_matches_the_jar(compiled):
    from fastbee.app.common.utils.html.rich_text_sanitizer import sanitize

    inputs = corpus()
    expected = java(compiled, "sanitize", inputs)
    got = [sanitize(html) for html in inputs]
    assert not report(inputs, expected, got), report(inputs, expected, got)


CSS_PROPERTIES = [
    "color",
    "background",
    "background-color",
    "text-align",
    "margin",
    "padding",
    "font",
    "font-size",
    "border",
    "border-radius",
    "width",
    "height",
    "display",
    "position",
    "content",
    "list-style",
    "-moz-opacity",
    "-webkit-transform",
    "unknown-prop",
    "COLOR",
    "z-index",
    "opacity",
    "text-decoration",
    "background-image",
    "-ms-border-radius",
]
CSS_VALUES = [
    "red",
    "#ff0000",
    "#f00",
    "1px",
    "-5px",
    "10.5%",
    "1e3px",
    "0",
    "rgb(1, 2, 3)",
    "rgba(0,0,0,.5)",
    "url('https://a.example/a.png')",
    "url(x)",
    '"Times New Roman"',
    "'serif'",
    "calc(100% - 10px)",
    "!important",
    "solid dotted",
    "center",
    "translate(1px, 2px)",
    "linear-gradient(red, blue)",
    "hsl(0, 100%, 50%)",
    "U+0-7F",
    "1.5",
    "5.",
    ".5",
    "10Q",
    "10 q",
    "a\\62 c",
    '"a\\22 b"',
    "/* comment */",
    "1px /* c */ solid",
    "@media",
    "\\{",
    "var(--x)",
    "attr(data-x)",
    "counter(x)",
    "format('woff')",
    "local(x)",
    "rect(1,2,3,4)",
    "1px,",
    "(",
    ")",
    "[",
    "]",
    "{",
    "}",
    "~=",
    "||",
    ":",
    "-",
    "+",
    ".",
    "_x",
    "\\x",
    "u",
    "U+26",
    "url",
    "URL(x)",
    "url(",
    "#",
    "#zzz",
    '"unterminated',
    "'un\nterminated'",
    "\\",
    "&#0;",
    "0.000",
    "-0",
    "007",
    "1E5px",
    "1e5PX",
    "1e",
    "5em 5EX",
    "5 5px",
    "10deg",
    "10ms",
    "10hz",
    "10dpi",
    "10unknown",
]


def random_css(count: int, seed: int = 20260314) -> list:
    """Seeded declarations built from the pieces that stress the CSS tokenizer and the schema."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        parts = []
        for _ in range(rng.randint(1, 6)):
            roll = rng.random()
            if roll < 0.75:
                parts.append(f"{rng.choice(CSS_PROPERTIES)}{rng.choice([':', ': ', ' :', ''])}")
                parts += [rng.choice(CSS_VALUES) for _ in range(rng.randint(0, 4))]
                parts.append(rng.choice([";", "; ", "", " ;", "/* end */"]))
            elif roll < 0.85:
                parts.append(rng.choice(CSS_VALUES))
            else:
                parts.append(rng.choice(["", " ", "\n", "\t", "/* c */", "<!--", "-->", "\ufeff"]))
        out.append("".join(parts))
    return out


def test_the_css_filter_matches_the_jar(compiled):
    from fastbee.app.common.utils.html.rich_text_sanitizer import ELEMENTS

    inputs = random_css(1500)
    expected = [value or "" for value in java(compiled, "css", inputs)]
    styling = ELEMENTS["p"].attr_policies["style"]
    got = [unicode(styling.sanitize_css_properties(utf16(css)) or "") for css in inputs]
    assert not report(inputs, expected, got), report(inputs, expected, got)
