"""Messages must read as JDK 8's MessageFormat and the live Java backend read them.

The MessageFormat oracle is a tiny Java program run with the local JDK 8; each test feeds
the same inputs to Java and to the Python port and compares the output line by line.
The language table was recorded from the Java backend (docs/notes/runtime-observations.md).
"""

import datetime as dt
import subprocess
from pathlib import Path

import pytest

from fastbee.settings import RESOURCES
from fastbee.web import i18n
from fastbee.web.errors import JavaError
from fastbee.web.text import format_placeholder

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
I18N = RESOURCES / "i18n"
LOCALES = {"zh-CN": ("zh", "CN"), "en-US": ("en", "US")}
ARG_SETS = [("A0", 2, 3.5), (1234567, 1234.5678, None), ("a", "b", "c")]
FIXED = ["A0", 2, 3.5, -2.5, 1234567, 1234.5678, 2.5, 0.1255, dt.datetime(1970, 1, 1, 8), True, 5, 0.0, 100]
PATTERNS = [
    "{0} and {1} and {2}",
    "{} and {x} and {min}",
    "It''s '{0}' {1}",
    "'a' {0} 'b''c' 'unterminated",
    "{0}{1}{{0}} '{0}' '{'0'}'",
    "{13} {99} {-1} {2147483648} {+1} {01}",
    "{1,number} {1,number,integer} {7,number,percent} {1,number,currency} {3,number,currency} {5,number,currency}",
    "{5,number,#.00} {5,number,#,##0.0#} {5,number,0.000} {2,number,#,##0.###} {5,number,0} {0,number,#,##0.00}",
    "{1} {4} {5} {6} {7} {11} {12} {10} {3} {9}",
    "{8,date} {8,date,short} {8,date,medium} {8,date,long} {8,date,full} {8,date,yyyy-MM-dd'T'HH:mm:ss.SSSXXX}",
    "{8,time} {8,time,short} {8,time,medium} {8,time,long} {8,time,full} {8,time,hh:mm a} {8,date,EEEE MMMM d}",
    "{1,choice,0#none|1#one|1<many} {6,choice,0#none|1#one|1<many} {0,choice,0#none|1#one|1<many} {3,choice,0#none|1#one|1<many} {2,choice,0#none|1#one|1<many}",
    "{2,number} {2,date} {4,date} {9,date} {9,unknown}",
    "Unmatched {0",
    "} and { alone",
    "{0,number,bad!pattern} {0,number,'x'#.##}",
    "  { 1 }  {1,number, INTEGER} {1, NUMBER, #,##0}  ",
]


@pytest.fixture(scope="session")
def compiled():
    target = ORACLE / "MessageFormatOracle.class"
    if not target.exists() or target.stat().st_mtime < (ORACLE / "MessageFormatOracle.java").stat().st_mtime:
        subprocess.run(
            [
                str(JDK / "javac"),
                "-encoding",
                "UTF-8",
                "-d",
                str(ORACLE),
                str(ORACLE / "MessageFormatOracle.java"),
            ],
            check=True,
        )


def java(*args: str, stdin: str = "") -> list[str]:
    run = subprocess.run(
        [
            str(JDK / "java"),
            "-Duser.timezone=Asia/Shanghai",
            "-cp",
            str(ORACLE),
            "MessageFormatOracle",
            *args,
        ],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.splitlines()


pytestmark = pytest.mark.skipif(not (JDK / "java").exists(), reason="JDK 8 is not installed")


def render(pattern: str, args: tuple, locale: str) -> str:
    """The formatted text, or the exception line the oracle prints when MessageFormat rejects the pattern."""
    try:
        return i18n.format_message(pattern, *args, locale=locale)
    except (JavaError, ValueError) as error:
        return "!IllegalArgumentException: " + str(error)


@pytest.mark.parametrize("locale", LOCALES)
def test_every_message_formats_as_java_does(compiled, locale):
    for name in ("messages.properties", "messages_zh_CN.properties", "messages_en_US.properties"):
        expected = java("bundles", *LOCALES[locale], str(I18N / name))
        messages = i18n.parse_properties((I18N / name).read_text(encoding="iso-8859-1"))
        actual = []
        for key in sorted(messages):
            text = messages[key]
            actual.append(f"{key}\t-\t{text}")
            actual += [f"{key}\t{set}\t{render(text, args, locale)}" for set, args in enumerate(ARG_SETS)]
        assert "\n".join(actual) == "\n".join(expected), name


@pytest.mark.parametrize("locale", LOCALES)
def test_edge_patterns_format_as_java_does(compiled, locale):
    expected = java("patterns", *LOCALES[locale], stdin="\n".join(PATTERNS))
    actual = [render(pattern, tuple(FIXED), locale) for pattern in PATTERNS]
    for pattern, mine, theirs in zip(PATTERNS, actual, expected):
        assert mine == theirs, (pattern, mine, theirs)


def test_language_resolution_table():
    recorded = [  # (header, saved login language) -> language of the response messages
        ((None, None), "en-US"),
        (("zh-CN", None), "zh-CN"),
        (("zh", None), "zh-CN"),
        (("en", None), "en-US"),
        (("zh-cn", None), "zh-CN"),
        (("fr-FR", None), "fr-FR"),
        (("undefined", None), "en-US"),
        (("null", None), "en-US"),
        (("zh_CN", None), "en-US"),
        (("en-US-x", None), "en-US"),
        (("", None), "en-US"),
        (("ZH-CN", None), "zh-CN"),
        ((None, "zh-CN"), "zh-CN"),
        (("zh", "zh"), "zh-CN"),
        ((None, "fr-FR"), "fr-FR"),
        ((None, ""), "en-US"),
        (("-CN", None), "-CN"),
    ]
    for (header, saved), locale in recorded:
        assert i18n.resolve_language(header, saved) == locale, (header, saved)
    # ArrayIndexOutOfBoundsException on language.split("-")[1] or [0]: the body is {"msg":"1"|"0","code":500}
    for header, saved, index in [
        ("-", None, "0"),
        ("-", "zh-CN", "0"),
        ("en-", None, "1"),
        (None, "zh", "1"),
        ("undefined", "zh", "1"),
        ("null", "zh", "1"),
        ("", "zh", "1"),
    ]:
        with pytest.raises(JavaError) as raised:
            i18n.resolve_language(header, saved)
        assert str(raised.value) == index, (header, saved)


@pytest.fixture(autouse=True)
def fresh_bundles():
    i18n._CACHE.clear()
    yield
    i18n._CACHE.clear()


def test_bundle_search_follows_the_jdk(monkeypatch):
    """ResourceBundle.getBundle("i18n.messages", locale), printed by the JDK for three default locales."""
    recorded = {  # requested language -> which bundle answered the update key, and the query message
        "zh-CN": {
            "fr-FR": ("zh_CN", "查询成功"),
            "zh-TW": ("zh_CN", "查询成功"),
            "en-US": ("en_US", "The query succeeds"),
            "en-GB": ("zh_CN", "查询成功"),
            "zh-CN": ("zh_CN", "查询成功"),
            "de-DE": ("zh_CN", "查询成功"),
            "-CN": ("zh_CN", "查询成功"),
            "fr": ("zh_CN", "查询成功"),
        },
        "en-US": {
            "fr-FR": ("en_US", "The query succeeds"),
            "zh-TW": ("en_US", "The query succeeds"),
            "en-US": ("en_US", "The query succeeds"),
            "en-GB": ("en_US", "The query succeeds"),
            "zh-CN": ("zh_CN", "查询成功"),
            "de-DE": ("en_US", "The query succeeds"),
            "-CN": ("en_US", "The query succeeds"),
            "fr": ("en_US", "The query succeeds"),
        },
        "fr-FR": {
            "fr-FR": ("base", "查询成功"),
            "zh-TW": ("base", "查询成功"),
            "en-US": ("en_US", "The query succeeds"),
            "en-GB": ("base", "查询成功"),
            "zh-CN": ("zh_CN", "查询成功"),
            "de-DE": ("base", "查询成功"),
            "-CN": ("base", "查询成功"),
            "fr": ("base", "查询成功"),
        },
    }
    for default, table in recorded.items():
        language, _, country = default.partition("-")
        for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("LANG", f"{language}_{country}.UTF-8")
        assert i18n.system_locale() == default
        i18n._CACHE.clear()
        for requested, (update, query) in table.items():
            messages = i18n.bundle(requested)
            assert messages["dict.update.failed.type.exists"].startswith(
                {"zh_CN": "修改", "base": "新增", "en_US": "Failed"}[update]
            ), (default, requested)
            assert messages["query.success"] == query, (default, requested)
    monkeypatch.setenv("LC_ALL", "")  # an empty LC_ALL does not win
    monkeypatch.setenv("LC_MESSAGES", "fr_FR.UTF-8")
    assert i18n.system_locale() == "fr-FR"
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name)
    assert i18n.system_locale() == "en"


def test_bundle_chain_matches_resource_bundle(compiled):
    for locale, (language, country) in LOCALES.items():
        expected = dict(line.split("\t", 1) for line in java("lookup", language, country, str(I18N)))
        merged = i18n.bundle(locale)
        assert {key: merged.get(key, "<missing>").replace("\n", "\\n") for key in expected} == expected, (
            locale
        )
    assert len(i18n.bundle("en-US")) == 343 and len(i18n.bundle("zh-CN")) == 342


def test_bundle_reads_what_the_live_backend_returned():
    zh, en = i18n.bundle("zh-CN"), i18n.bundle("en-US")
    assert zh["user.logout.success"] == "退出成功"
    assert en["query.success"] == "The query succeeds"
    assert (
        i18n.message("user.password.retry.limit.exceed", 5, 10, locale="zh-CN")
        == "密码输入错误5次，帐户锁定10分钟"
    )


def test_string_utils_format_matches_hutool_5_8_20():
    # template, arguments -> output, printed by StrFormatter.format from the hutool-all 5.8.20 jar
    recorded = [
        ("a{}b{}c", ("x", "y"), "axbyc"),
        ("a{}", ("x", "y"), "ax"),
        ("a", ("x",), "a"),
        ("a\\{}b", ("x",), "a{}b"),
        ("a\\\\{}b", ("x",), "a\\xb"),
        ("\\{}", ("x",), "{}"),
        ("{ }", ("x",), "{ }"),
        ("a{}b{}", ("x",), "axb{}"),
        ("{}{}{}", ("x", "y"), "xy{}"),
        ("a\\\\\\{}b", ("x",), "a\\\\xb"),
        ("", ("x",), ""),
        ("{}", ("",), ""),
        ("a{}b{}", ("x", None), "axbnull"),
        ("\\{}{}", ("p", "q"), "{}p"),
        ("\\\\\\\\{}", ("p",), "\\\\\\p"),
    ]
    for template, args, output in recorded:
        assert format_placeholder(template, *args) == output, (template, args)
    assert format_placeholder("a{}b") == "a{}b" and format_placeholder(None, "x") is None
