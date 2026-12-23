"""Spring's parseLocale and the JDK's language tag against the jars (tests/oracle/LocaleOracle.java):
what a lang request parameter stores, and the Content-Language the view rendering writes."""

from __future__ import annotations

import base64

from fastbee.web import locale
from fastbee.web.errors import JavaError
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

VALUES = [
    "zh_CN",
    "en_US",
    "en-US",
    "zh",
    "fr",
    "iw",
    "he",
    "HE",
    "ZH_cn",
    "a_b_c_d",
    "zh_Hant_TW",
    "en_US_POSIX",
    "de_DE__1996",
    "de-DE-1996",
    "de_DE_POSIX_1996",
    "en_US_abc",
    "en_us_POSIX",
    "en_US_1234",
    "en_US_12345_6789",
    "en_US_1996_",
    "no_NO_NY",
    "no_NO_NY_x",
    "en_US_",
    "en_",
    "en",
    "e",
    "abcdefgh",
    "abcdefghi",
    "en_123",
    "en_1234",
    "en_US_123456789",
    "fr_FR_ô",
    "",
    "_",
    "__",
    "en!",
    "en_ U S",
    "zh_CN_#Hans",
    "zh__#Hans",
    "en_ GB",
    "und",
    "in_ID",
    "ji",
    "sgn_BE_FR",
    "sl_rozaj",
    "de-CH-1901",
    "hy-Latn-IT-arevela",
    "EN-us",
    "zh-Hans-CN",
    "abc-DE",
    "a-DE",
    "e",
    "en US",
]


def decode(text: str) -> str | None:
    return None if text == "null" else base64.b64decode(text).decode()


def encode(value: str | None) -> str:
    return "-" if value is None else base64.b64encode(value.encode()).decode()


def test_parse_locale_and_its_tag_agree_with_the_jars():
    answers = jdk_oracle.run("LocaleOracle", "\n".join(encode(value) for value in VALUES) + "\n").splitlines()
    assert len(answers) == len(VALUES)
    expected = [
        answer if answer.startswith("!") or answer == "null" else decode(answer) for answer in answers
    ]
    ported = []
    for value in VALUES:
        try:
            parsed = locale.parse_locale(value)
            ported.append("null" if parsed is None else locale.language_tag(parsed))
        except JavaError as error:
            ported.append(f"!{error.java_class}\t{encode(error.message)}")
    assert ported == expected


def test_a_well_formed_parameter_keeps_the_language_and_the_region():
    assert locale.to_language_tag("zh_CN") == "zh-CN"
    assert locale.to_language_tag("en_us") == "en-US"
    assert locale.to_language_tag("fr") == "fr"
