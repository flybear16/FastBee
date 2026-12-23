"""Bean Validation as the Java backend runs it before a ``@Validated`` handler argument reaches its
handler (Hibernate Validator 6.2.5): the constraint annotations on the bean's fields and getters,
which the generated beans carry as ``__constraints__``, each with Java's rule for a null, an empty
string and an empty collection.

The constraints of the backend all carry their message, in Chinese; the few defaults Hibernate
Validator would look up are below.  ``{name}`` in a message is the annotation argument of that name.

When several constraints fail, the Java backend answers one of the messages at random: it walks
its violations out of a HashSet.  This module lists them in declaration order, the class's own
properties before its superclasses', and the first one is answered (docs/architecture.md).
"""

from __future__ import annotations

import re
import stringprep
import unicodedata
from decimal import Decimal
from typing import Any

from fastbee.web.errors import BindFailure
from fastbee.web.jackson import JavaBean

# XssValidator: the HTML fragments of a value are joined and must then be the whole text
_HTML = re.compile(r"<(\S*?)[^>]*>.*?|<.*? />")


def containsHtml(value: str) -> bool:  # noqa: N802
    joined = "".join(match.group() for match in _HTML.finditer(value))
    return _HTML.fullmatch(joined) is not None


def _length(value: Any) -> int | None:
    if isinstance(value, (str, bytes, list, tuple, dict, set, frozenset)):
        return len(value)
    return None


def _number(value: Any) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, Decimal)):
        return int(value)  # Hibernate Validator compares the long value
    return None


def _xss(value: Any, arguments: dict) -> bool:
    return value is None or not str(value).strip() or not containsHtml(value)


def _not_blank(value: Any, arguments: dict) -> bool:
    return value is not None and bool(str(value).strip())


def _not_null(value: Any, arguments: dict) -> bool:
    return value is not None


def _not_empty(value: Any, arguments: dict) -> bool:
    length = _length(value)
    return length is not None and length > 0


def _size(value: Any, arguments: dict) -> bool:
    length = _length(value)
    return length is None or arguments.get("min", 0) <= length <= arguments.get("max", 2147483647)


def _min(value: Any, arguments: dict) -> bool:
    number = _number(value)
    return number is None or number >= arguments.get("value", 0)


def _max(value: Any, arguments: dict) -> bool:
    number = _number(value)
    return number is None or number <= arguments.get("value", 2147483647)


# AbstractEmailValidator and DomainNameUtil of Hibernate Validator 6.2.5: their patterns as they
# stand, with the possessive quantifiers of the domain written as atomic groups for Python's re
_EMAIL_ATOM = r"[a-z0-9!#$%&'*+/=?^_`{|}~\u0080-\uffff-]"
_EMAIL_QUOTED_ATOM = r'"(?:[a-z0-9!#$%&' + "'" + r'*.(),<>\[\]:;  @+/=?^_`{|}~\u0080-\uffff-]|\\\\|\\")+"'
_EMAIL_LOCAL_PART = re.compile(
    rf"(?:{_EMAIL_ATOM}+|{_EMAIL_QUOTED_ATOM})(?:\.(?:{_EMAIL_ATOM}+|{_EMAIL_QUOTED_ATOM}))*", re.IGNORECASE
)
_DOMAIN_ATOM = r"[a-z\u0080-\uffff0-9!#$%&'*+/=?^_`{|}~]"
_DOMAIN_LABEL = rf"(?:{_DOMAIN_ATOM}-*)*(?>{_DOMAIN_ATOM}++)"
_IPV6 = (
    r"(?:(?:[0-9a-fA-F]{1,4}:){7,7}[0-9a-fA-F]{1,4}|(?:[0-9a-fA-F]{1,4}:){1,7}:|(?:[0-9a-fA-F]{1,4}:){1,6}:[0-9a-fA-F]{1,4}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,5}(?::[0-9a-fA-F]{1,4}){1,2}|(?:[0-9a-fA-F]{1,4}:){1,4}(?::[0-9a-fA-F]{1,4}){1,3}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,3}(?::[0-9a-fA-F]{1,4}){1,4}|(?:[0-9a-fA-F]{1,4}:){1,2}(?::[0-9a-fA-F]{1,4}){1,5}"
    r"|[0-9a-fA-F]{1,4}:(?:(?::[0-9a-fA-F]{1,4}){1,6})|:(?:(?::[0-9a-fA-F]{1,4}){1,7}|:)"
    r"|fe80:(?::[0-9a-fA-F]{0,4}){0,4}%[0-9a-zA-Z]{1,}"
    r"|::(?:ffff(:0{1,4}){0,1}:){0,1}(?:(?:25[0-5]|(?:2[0-4]|1{0,1}[0-9]){0,1}[0-9])\.){3,3}(?:25[0-5]|(?:2[0-4]|1{0,1}[0-9]){0,1}[0-9])"
    r"|(?:[0-9a-fA-F]{1,4}:){1,4}:(?:(?:25[0-5]|(?:2[0-4]|1{0,1}[0-9]){0,1}[0-9])\.){3,3}(?:25[0-5]|(?:2[0-4]|1{0,1}[0-9]){0,1}[0-9])"
    ")"
)
_EMAIL_DOMAIN = re.compile(
    rf"{_DOMAIN_LABEL}(?:\.{_DOMAIN_LABEL})*"
    r"|\[[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\]|\[IPv6:" + _IPV6 + r"\]",
    re.IGNORECASE,
)


_PROHIBITED = tuple(
    getattr(stringprep, f"in_table_c{number}") for number in ("12", "22", "3", "4", "5", "6", "7", "8", "9")
)
_PUNYCODE_DIGITS = "abcdefghijklmnopqrstuvwxyz0123456789"


def _nameprep(label: str) -> str:
    """java.net.StringPrep.prepare for the nameprep profile (RFC 3491) without ALLOW_UNASSIGNED: the
    characters of tables B.1 dropped and B.2 mapped, NFKC, then the checks for an unassigned code
    point, a prohibited one and the BiDi rule.  A failed check is a ParseException there."""
    mapped = "".join(stringprep.map_table_b2(char) for char in label if not stringprep.in_table_b1(char))
    prepared = unicodedata.normalize("NFKC", mapped)
    for char in prepared:
        if stringprep.in_table_a1(char):
            raise ValueError("An unassigned code point was found in the input")
        if any(table(char) for table in _PROHIBITED):
            raise ValueError("A prohibited code point was found in the input")
    right_to_left = [stringprep.in_table_d1(char) for char in prepared]
    if any(right_to_left):  # RandALCat characters: first and last, and never mixed with LCat ones
        if not right_to_left[0] or not right_to_left[-1] or any(stringprep.in_table_d2(c) for c in prepared):
            raise ValueError("The input does not conform to the rules for BiDi code points.")
    return prepared


def _punycode_adapt(delta: int, count: int, first: bool) -> int:
    delta = delta // 700 if first else delta // 2
    delta += delta // count
    bias = 0
    while delta > 455:  # ((base - tmin) * tmax) / 2
        delta //= 35
        bias += 36
    return bias + 37 * delta // (delta + 38)


def _punycode_encode(text: str) -> str:
    """java.net.Punycode.encode (RFC 3492): the basic code points first, a delimiter when more
    follow, then the others as generalized variable-length integers."""
    points = [ord(char) for char in text]
    out = [point for point in points if point < 128]
    basic_count = len(out)
    h = basic_count
    if h < len(points):
        out.append(45)
    n, delta, bias = 128, 0, 72
    while h < len(points):
        m = min(point for point in points if point >= n)
        if m - n > (2**31 - 1 - delta) // (h + 1):
            raise ValueError("The input is invalid.")
        delta += (m - n) * (h + 1)
        n = m
        for point in points:
            if point < n:
                delta += 1
                if delta >= 2**31:
                    raise ValueError("The input is invalid.")
            if point == n:
                q, k = delta, 36
                while True:
                    t = 1 if k <= bias else 26 if k >= bias + 26 else k - bias
                    if q < t:
                        break
                    out.append(ord(_PUNYCODE_DIGITS[t + (q - t) % (36 - t)]))
                    q = (q - t) // (36 - t)
                    k += 36
                out.append(ord(_PUNYCODE_DIGITS[q]))
                bias = _punycode_adapt(delta, h + 1, h == basic_count)
                delta = 0
                h += 1
        delta += 1
        n += 1
    return "".join(chr(point) for point in out)


def _idn_to_ascii(domain: str) -> str:
    """java.net.IDN.toASCII without STD3 rules: every label as it is when ASCII, else nameprepped
    and written as Punycode; a label of more than 63 characters, or one that nameprep empties, is
    an IllegalArgumentException."""
    labels = []
    for label in domain.split("."):
        if not label.isascii():
            label = _nameprep(label)
            if label == "":
                raise ValueError("Empty label is not a legal name")
            if not label.isascii():
                if label[:4].lower() == "xn--":
                    raise ValueError("The input starts with the ACE Prefix")
                label = "xn--" + _punycode_encode(label)
        if len(label) > 63:
            raise ValueError("The label in the input is too long")
        labels.append(label)
    return ".".join(labels)


def _valid_email_domain(domain: str) -> bool:
    """DomainNameUtil.isValidDomainAddress with EMAIL_DOMAIN_PATTERN: IDN.toASCII is the validity
    check (its result only has to fit the length), the pattern reads the domain as it was given."""
    if domain.endswith("."):
        return False
    try:
        ascii_form = _idn_to_ascii(domain)
    except (ValueError, UnicodeError):
        return False
    return len(ascii_form) <= 255 and _EMAIL_DOMAIN.fullmatch(domain) is not None


def _email(value: Any, arguments: dict) -> bool:
    # null and the empty string pass; the text splits at its last @
    if value is None or value == "":
        return True
    text = str(value)
    at = text.rfind("@")
    if at < 0:  # no @ at all; an empty local part fails its pattern
        return False
    local, domain = text[:at], text[at + 1 :]
    return len(local) <= 64 and _EMAIL_LOCAL_PART.fullmatch(local) is not None and _valid_email_domain(domain)


def _pattern(value: Any, arguments: dict) -> bool:
    return value is None or re.search(arguments["regexp"], str(value)) is not None


_RULES = {
    "Xss": _xss,
    "NotBlank": _not_blank,
    "NotNull": _not_null,
    "NotEmpty": _not_empty,
    "Size": _size,
    "Min": _min,
    "Max": _max,
    "Email": _email,
    "Pattern": _pattern,
}

# Hibernate Validator's ValidationMessages, for an annotation that names no message
_DEFAULTS = {  # read from the validator's own bundles
    "zh": {
        "NotBlank": "不能为空",
        "NotNull": "不能为null",
        "NotEmpty": "不能为空",
        "Size": "个数必须在{min}和{max}之间",
        "Min": "最小不能小于{value}",
        "Max": "最大不能超过{value}",
        "Email": "不是一个合法的电子邮件地址",
        "Pattern": '需要匹配正则表达式"{regexp}"',
    },
    "en": {
        "NotBlank": "must not be blank",
        "NotNull": "must not be null",
        "NotEmpty": "must not be empty",
        "Size": "size must be between {min} and {max}",
        "Min": "must be greater than or equal to {value}",
        "Max": "must be less than or equal to {value}",
        "Email": "must be a well-formed email address",
        "Pattern": 'must match "{regexp}"',
    },
}


class ValidationFailure(BindFailure):
    """MethodArgumentNotValidException: GlobalExceptionHandler answers the first violation's message."""


def message_of(name: str, arguments: dict, language: str = "en") -> str:
    template = arguments.get("message") or _DEFAULTS["zh" if language.lower().startswith("zh") else "en"].get(
        name, name
    )
    return re.sub(r"\{(\w+)\}", lambda match: str(arguments.get(match.group(1), match.group(0))), template)


def violations(bean: Any, path: str = "", language: str = "en") -> list[tuple[str, str]]:
    """Every constraint the bean fails as (property path, message), the class's own properties
    in declaration order before its superclasses', each property's constraints in annotation
    order.  A ``Valid`` constraint descends into the bean it is on."""
    out = []
    for prop, constraints in bean.all_constraints():
        value = getattr(bean, prop, None)
        where = f"{path}.{prop}" if path else prop
        for name, arguments in constraints:
            if name == "Valid":
                if isinstance(value, JavaBean):
                    out += violations(value, where, language)
                continue
            rule = _RULES.get(name)
            if rule is not None and not rule(value, arguments):
                out.append((where, message_of(name, arguments, language)))
    return out


def validate(bean: Any, language: str = "en") -> None:
    """What the @Validated marker on a handler argument does: fail with the first violation."""
    if not isinstance(bean, JavaBean):
        return
    failed = violations(bean, language=language)
    if failed:
        raise ValidationFailure(failed[0][1])
