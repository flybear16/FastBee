"""java.util.Locale's language tag, over org.springframework.util.StringUtils.parseLocale: what
SessionLocaleResolver stores for a lang request parameter (LocaleChangeInterceptor reads it), and
the tag Content-Language carries.  Ported from the JDK 8 and spring-core 5.3.39 sources and checked
against both (tests/oracle/LocaleOracle.java).  A tag of one token is read as BCP 47 up to its
variants; the grandfathered tags, the extensions and an extlang are not ported."""

from __future__ import annotations

import re

from fastbee.web.errors import JavaError
from fastbee.web.text import java_is_whitespace

# the JDK keeps the old ISO 639 codes in a Locale and maps them back in a language tag
_OLD_CODES = {"he": "iw", "yi": "ji", "id": "in"}
_NEW_CODES = {"iw": "he", "ji": "yi", "in": "id"}


def _alpha(text: str) -> bool:
    return text.isascii() and text.isalpha()


def _numeric(text: str) -> bool:
    return text.isascii() and text.isdigit()


def _alnum(text: str) -> bool:
    return text.isascii() and text.isalnum()


def parse_locale(value: str | None) -> tuple[str, str, str] | str | None:
    """StringUtils.parseLocale: (language, country, variant) as a Locale keeps them; for a value
    of one token, which Spring parses as a BCP 47 tag, the tag of that Locale as text; None where it
    returns null.  Raises JavaError where it throws IllegalArgumentException for a part with a
    character that is not a letter, a digit, a space, an underscore, a hash or a dash."""
    if value is None:
        return None
    tokens = [token for token in re.split("[_ ]", value) if token]  # StringTokenizer over "_" and " "
    if len(tokens) == 1:
        _validate_locale_part(value)
        resolved = parse_language_tag(value)
        if resolved[0]:
            return resolved[1]
    language = tokens[0] if tokens else ""
    country = tokens[1] if len(tokens) > 1 else ""
    _validate_locale_part(language)
    _validate_locale_part(country)
    variant = ""
    if len(tokens) > 2:
        # There is definitely a variant, although it may be empty, like in language_country__variant.
        variant_start = value.find(country, len(language)) + len(country)
        variant = value[variant_start:]
        variant = variant[
            next((i for i, char in enumerate(variant) if not java_is_whitespace(char)), len(variant)) :
        ]
        if variant.startswith("_"):
            variant = variant.lstrip("_")
    if not variant and country.startswith("#"):  # the legacy form of a script, kept in the variant
        variant, country = country, ""
    if not language:
        return None
    return language.lower(), country.upper(), variant


def _validate_locale_part(part: str) -> None:
    if any(not (char.isalnum() or char in " _#-") for char in part):
        raise JavaError(
            f'Locale part "{part}" contains invalid characters', "java.lang.IllegalArgumentException"
        )


def parse_language_tag(value: str) -> tuple[bool, str]:
    """Locale.forLanguageTag(value), as (whether it has a language, its toLanguageTag text), for a
    tag made of a language, a script, a region and variants.  A subtag that does not fit is left
    out, as the JDK does; an extlang after the language is kept with it, which the JDK does
    differently (it takes the extlang as the language); grandfathered tags and extensions read und."""
    subtags = value.split("-")
    position = 0

    def take(predicate) -> str:
        nonlocal position
        found = subtags[position] if position < len(subtags) and predicate(subtags[position]) else ""
        position += bool(found)
        return found

    language = take(_is_language).lower()  # the builder stores the language in lower case
    language = _OLD_CODES.get(language, language)
    extlangs = []
    if language:
        while len(extlangs) < 3 and position < len(subtags) and _is_extlang(subtags[position]):
            extlangs.append(subtags[position])
            position += 1
    if extlangs:
        language = "-".join([language, *extlangs])  # kept with the language, which makes it ill-formed
    script = take(_is_script)
    region = take(_is_region)
    variants = []
    while position < len(subtags) and _is_variant(subtags[position]):
        variants.append(subtags[position])
        position += 1
    parts = []
    if _is_language(language):
        parts.append(_NEW_CODES.get(language, language))
    has_subtag = False
    if region:
        parts.append(region.upper())
        has_subtag = True
    if script:
        parts.insert(1, script.capitalize())
        has_subtag = True
    parts.extend(variants)
    if not parts and (has_subtag or True):
        parts = ["und"]
    return bool(_is_language(language)), "-".join(parts)


def language_tag(locale: tuple[str, str, str] | str | None) -> str:
    """Locale.toLanguageTag through LanguageTag.parseLocale for a locale made of a language, a
    country and a variant: a well-formed language and region in BCP 47 form, the well-formed
    variants after them, the others under x-lvariant; und without a language."""
    if locale is None:
        return "und"
    if isinstance(locale, str):
        return locale
    language, country, variant = locale
    language = _OLD_CODES.get(language, language)  # the constructor stores the old codes
    parts: list[str] = []
    if _is_language(language):
        parts.append(_NEW_CODES.get(language, language))
    has_subtag = False
    if _is_region(country):
        parts.append(country.upper())
        has_subtag = True
    if parts == ["no", "NO"] and variant == "NY":
        parts[0], variant = "nn", ""
    private_use = None
    subtags = variant.split("_")
    position = 0
    while position < len(subtags) and _is_variant(subtags[position]):
        parts.append(subtags[position])
        has_subtag = True
        position += 1
    ill_formed = []
    while position < len(subtags) and _is_privateuse_subtag(subtags[position]):
        ill_formed.append(subtags[position])
        position += 1
    if ill_formed:
        private_use = "lvariant-" + "-".join(ill_formed)
    if not parts and (has_subtag or private_use is None):
        parts = ["und"]
    if private_use is not None:
        parts.append("x-" + private_use)
    return "-".join(parts)


def _is_language(text: str) -> bool:
    return 2 <= len(text) <= 8 and _alpha(text)


def _is_extlang(text: str) -> bool:
    return len(text) == 3 and _alpha(text)


def _is_script(text: str) -> bool:
    return len(text) == 4 and _alpha(text)


def _is_region(text: str) -> bool:
    return (len(text) == 2 and _alpha(text)) or (len(text) == 3 and _numeric(text))


def _is_variant(text: str) -> bool:
    return (5 <= len(text) <= 8 and _alnum(text)) or (
        len(text) == 4 and text.isascii() and text[0].isdigit() and _alnum(text)
    )


def _is_privateuse_subtag(text: str) -> bool:
    return 1 <= len(text) <= 8 and _alnum(text)


def to_language_tag(value: str | None) -> str:
    """The Content-Language a lang parameter of this text leads to."""
    return language_tag(parse_locale(value))
