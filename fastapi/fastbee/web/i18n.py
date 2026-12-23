"""Message bundles: the same messages*.properties files the Java backend reads.

LanguageInterceptor picks the request's language: the `language` header (a value without a
country part maps `zh` to zh-CN and anything else to en-US), else the language saved with the
login, else en-US. A language with no bundle of its own reads the Java default locale's bundle, else messages.properties,
as ResourceBundle searches. `{} keys` are filled by StringUtils.format (web/text.py), never by MessageFormat,
which rejects `{}` on this JDK.

Arguments go through java.text.MessageFormat with the JDK 8 rules. Typed arguments
(`{0,number}`, `{0,date}`) use the JDK's patterns for the two locales the product ships;
another locale gets the en-US patterns.
"""

from __future__ import annotations

import datetime as dt
import math
import os
import re
from decimal import ROUND_HALF_EVEN, Decimal

from fastbee.settings import RESOURCES
from fastbee.web.errors import JavaError
from fastbee.web.text import java_split, java_str

I18N_DIR = RESOURCES / "i18n"
_CACHE: dict[str, dict[str, str]] = {}
_ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)")
_ESCAPED = {"n": "\n", "t": "\t", "r": "\r", "f": "\f"}
_INT32 = re.compile(r"[+-]?[0-9]+")
# Patterns of DateFormat and NumberFormat on JDK 8, read with toPattern().
_DATE = {
    "zh-CN": {
        "full": "yyyy'年'M'月'd'日' EEEE",
        "long": "yyyy'年'M'月'd'日'",
        "medium": "yyyy-M-d",
        "short": "yy-M-d",
    },
    "en-US": {
        "full": "EEEE, MMMM d, yyyy",
        "long": "MMMM d, yyyy",
        "medium": "MMM d, yyyy",
        "short": "M/d/yy",
    },
}
_TIME = {
    "zh-CN": {
        "full": "ahh'时'mm'分'ss'秒' z",
        "long": "ahh'时'mm'分'ss'秒'",
        "medium": "H:mm:ss",
        "short": "ah:mm",
    },
    "en-US": {"full": "h:mm:ss a z", "long": "h:mm:ss a z", "medium": "h:mm:ss a", "short": "h:mm a"},
}
_WORDS = {
    "zh-CN": {
        "months": (
            "一月",
            "二月",
            "三月",
            "四月",
            "五月",
            "六月",
            "七月",
            "八月",
            "九月",
            "十月",
            "十一月",
            "十二月",
        ),
        "days": ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"),
        "am": "上午",
        "pm": "下午",
    }
}
_CURRENCY = {"zh-CN": "￥", "en-US": "$"}


def parse_properties(text: str) -> dict[str, str]:
    """java.util.Properties.load: key=value lines, backslash escapes, comments, continued lines."""
    out: dict[str, str] = {}
    pending = ""
    for raw in text.lstrip("\ufeff").splitlines():
        line = pending + raw.lstrip()
        pending = ""
        if not line or line[0] in "#!":
            continue
        if _trailing_backslashes(line) % 2 == 1:
            pending = line[:-1]
            continue
        key, value = _split_entry(line)
        out[key] = value
    return out


def _trailing_backslashes(line: str) -> int:
    count = 0
    while count < len(line) and line[len(line) - 1 - count] == "\\":
        count += 1
    return count


def _split_entry(line: str) -> tuple[str, str]:
    """The key ends at the first unescaped '=', ':' or blank; then blanks, one separator, blanks."""
    length, index = len(line), 0
    while index < length and line[index] not in "=: \t\f":
        index += 2 if line[index] == "\\" else 1
    key = line[:index]
    while index < length and line[index] in " \t\f":
        index += 1
    if index < length and line[index] in "=:":
        index += 1
        while index < length and line[index] in " \t\f":
            index += 1
    return _unescape(key), _unescape(line[index:])


def _unescape(text: str) -> str:
    def repl(match: re.Match) -> str:
        esc = match.group(1)
        return chr(int(esc[1:], 16)) if len(esc) == 5 else _ESCAPED.get(esc, esc)

    return _ESCAPE.sub(repl, text)


def system_locale() -> str:
    """java.util.Locale.getDefault() on Linux: LC_ALL, else LC_MESSAGES, else LANG, else en."""
    value = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    language, _, country = value.partition(".")[0].partition("@")[0].partition("_")
    if language in ("C", "POSIX", ""):
        return "en"
    tag = f"{language.lower()}-{country.upper()}" if country else language.lower()
    return {"iw": "he", "in": "id", "ji": "yi"}.get(tag, tag)


def resolve_language(header: str | None, login_language: str | None) -> str:
    """The Locale the interceptor sets, as lang-REGION.

    Raises JavaError with "0" or "1" where the Java code throws ArrayIndexOutOfBoundsException:
    the header is only "-", or the saved login language has no country part.
    """
    if header is None or header in ("", "undefined", "null"):
        language = login_language or "en-US"
    elif "-" not in header:
        language = "zh-CN" if header == "zh" else "en-US"
    else:
        language = header
    parts = java_split(language, "-")
    if len(parts) < 2:
        raise JavaError(str(len(parts)))
    return f"{parts[0].lower()}-{parts[1].upper()}"


def bundle(locale: str) -> dict[str, str]:
    """The messages of a locale: the keys of its bundle over those of the bundles it falls back to."""
    if locale not in _CACHE:
        merged: dict[str, str] = {}
        for name in _candidates(locale):
            merged.update(parse_properties((I18N_DIR / name).read_text(encoding="iso-8859-1")))
        _CACHE[locale] = merged
    return _CACHE[locale]


def _candidates(locale: str) -> list[str]:
    """ResourceBundle's search, general to specific (measured on JDK 8): the locale's own
    messages_lang_REGION or messages_lang; if neither exists, the default locale's; else the base."""
    for tag in (locale, system_locale()):
        language, _, region = tag.partition("-")
        chain = ([f"messages_{language}_{region}"] if region else []) + [f"messages_{language}"]
        existing = [name for name in chain if (I18N_DIR / f"{name}.properties").exists()]
        if existing:
            return [f"{name}.properties" for name in reversed(existing + ["messages"])]
    return ["messages.properties"]


def format_message(text: str, *args, locale: str = "en-US") -> str:
    """java.text.MessageFormat: '' is a quote, 'x' is the literal x, {n[,type[,style]]} is argument n."""
    return "".join(
        element if isinstance(element, str) else _format(*element, args, locale) for element in _parse(text)
    )


def _parse(text: str) -> list:
    """MessageFormat's constructor: the pattern as text and (number, type, style) arguments.

    Raises JavaError where the constructor raises IllegalArgumentException: an index that is not
    an int, a negative index, an unknown type, or braces that do not close.
    """
    elements: list = []
    out: list[str] = []
    parts, part = ["", "", ""], -1  # part -1 is text; 0, 1, 2 are the argument's segments
    in_quote, braces, index = False, 0, 0
    while index < len(text):
        char = text[index]
        if part < 0:
            if char == "'" and text[index : index + 2] == "''":
                out.append("'")
                index += 2
                continue
            if char == "'":
                in_quote = not in_quote
            elif char == "{" and not in_quote:
                part, parts = 0, ["", "", ""]
            else:
                out.append(char)
        elif in_quote:
            parts[part] += char
            if char == "'":
                in_quote = False
        elif char == "," and part < 2:
            part += 1
        elif char == "{":
            braces += 1
            parts[part] += char
        elif char == "}" and braces == 0:
            number, kind, style = parts[0], parts[1].strip().lower(), parts[2]
            if kind not in ("", "number", "date", "time", "choice"):
                raise JavaError("unknown format type: " + parts[1])
            elements.append("".join(out))
            out = []
            elements.append((_argument_number(number), kind, style))
            part = -1
        elif char == "}":
            braces -= 1
            parts[part] += char
        else:
            in_quote = in_quote or char == "'"
            parts[part] += char
        index += 1
    if braces == 0 and part >= 0:
        raise JavaError("Unmatched braces in the pattern.")
    elements.append("".join(out))
    return elements


def _argument_number(segment: str) -> int:
    if not _INT32.fullmatch(segment) or not -(2**31) <= int(segment) < 2**31:
        raise JavaError("can't parse argument number: " + segment)
    number = int(segment)
    if number < 0:
        raise JavaError(f"negative argument number: {number}")
    return number


def _is_number(value) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _format(number: int, kind: str, style: str, args: tuple, locale: str) -> str:
    """MessageFormat.format for one argument, which raises while formatting a value of the wrong type."""
    if number >= len(args):
        return f"{{{number}}}"
    value = args[number]
    if value is None:
        return "null"
    if kind == "":
        if _is_number(value):
            return _number(value, "", locale)
        if isinstance(value, dt.datetime):
            return _date(value, "", style, locale)
        return java_str(value)
    if kind == "number":
        return _number(_numeric(value), style, locale)
    if kind in ("date", "time"):
        return _date(value, kind, style, locale)
    return _choice(_numeric(value), style)


def _numeric(value):
    if not _is_number(value):
        raise JavaError("Cannot format given Object as a Number")
    return value


def _number(value: float | Decimal, style: str, locale: str) -> str:
    """NumberFormat: #,##0.### by default, #,##0 for integer, #,##0% and ¤#,##0.00 for the rest.
    A custom style is a DecimalFormat pattern made of #, 0, ',' and '.'; other characters are ignored."""
    style = style.strip().lower()
    percent = style == "percent"
    value = value * 100 if percent else value
    if style in ("", "integer"):
        text = _decimal(value, 0, 0 if style == "integer" else 3)
    elif style == "currency":
        text = _CURRENCY.get(locale, "$") + _decimal(value, 2, 2).lstrip("-")
    else:
        whole, _, fraction = "".join(char for char in style if char in "#0,.").partition(".")
        text = _decimal(value, fraction.count("0"), len(fraction), whole.count("0"), "," in whole)
    text += "%" if percent else ""
    if value >= 0:
        return text
    return (
        "(" + text + ")" if style == "currency" and locale != "zh-CN" else "-" + text
    )  # en-US: ¤#,##0.00;(¤#,##0.00)


def _decimal(value, min_frac: int, max_frac: int, min_int: int = 1, grouping: bool = True) -> str:
    """At most max_frac fraction digits rounded HALF_EVEN, trailing zeros dropped, thousands groups."""
    number = Decimal(str(value) if isinstance(value, float) else value)
    number = number.quantize(Decimal(1).scaleb(-max_frac), rounding=ROUND_HALF_EVEN)
    whole, _, fraction = format(abs(number), "f").partition(".")
    fraction = fraction.rstrip("0").ljust(min_frac, "0")
    whole = whole.rjust(min_int, "0")
    if grouping:
        whole = f"{int(whole):,}"
    return whole + (
        "." + fraction if fraction else ""
    )  # without sign: _number writes it once, around the currency symbol


_DATE_LETTERS = set("GyYMLwWDdFEuaHkKhmsS")


def _date(value, kind: str, style: str, locale: str) -> str:
    """DateFormat, which also accepts an epoch in milliseconds; a non-date is Java's IllegalArgumentException."""
    from fastbee.web.jackson import APP_TZ, DB_TZ, format_date

    if isinstance(value, (bool, str)):
        raise JavaError("Cannot format given Object as a Date")
    if not isinstance(value, dt.datetime):
        value = dt.datetime.fromtimestamp(value / 1000, APP_TZ)
    locale = locale if locale in _DATE else "en-US"
    pattern = (_DATE if kind == "date" else _TIME)[locale]
    pattern = pattern.get({"": "medium"}.get(style.strip().lower(), style.strip().lower()), style)
    words = _WORDS.get(locale, {})
    local = (value.replace(tzinfo=DB_TZ) if value.tzinfo is None else value).astimezone(APP_TZ)

    def literal(match: re.Match) -> str:
        token = match.group(0)
        if token[0] == "E" and words:
            return "'" + words["days"][local.weekday()] + "'"
        if token[0] == "M" and words:
            return "'" + words["months"][local.month - 1] + "'"
        if token == "a" and words:
            return "'" + (words["am"] if local.hour < 12 else words["pm"]) + "'"
        if token[0] == "z":  # the zone name the JDK prints for Asia/Shanghai
            return "'CST'"
        return token

    return format_date(value, re.sub(r"E+|M{3,}|a|z+", literal, pattern))


def _choice(value, pattern: str) -> str:
    """ChoiceFormat `0#none|1#one|1<many`: the text of the last option whose limit is not above the value.
    `#` includes the limit; `<` uses the next double above it."""
    options = []
    for option in pattern.split("|"):
        cut = min((option.find(char) for char in "#<" if char in option), default=-1)
        limit = float(option[:cut].strip()) if cut > -1 else float("nan")
        options.append(
            (math.nextafter(limit, math.inf) if cut > -1 and option[cut] == "<" else limit, option[cut + 1 :])
        )
    chosen = options[0][1]
    for limit, text in options:
        if value >= limit:
            chosen = text
    return chosen


def message(key: str, *args, locale: str | None = None) -> str:
    if locale is None:
        from fastbee.web import context

        current = context.current()
        locale = current.locale if current is not None and current.locale else system_locale()
    text = bundle(locale).get(key)
    if text is None:
        raise JavaError(f"No message found under code '{key}' for locale '{locale.replace('-', '_')}'.")
    return format_message(text, *args, locale=locale) if args else text
