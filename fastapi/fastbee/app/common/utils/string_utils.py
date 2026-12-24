"""com.fastbee.common.utils.StringUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/StringUtils.java).

Only the members the security layer needs are ported so far; the rest of the class comes with
the system module.  Java picks the overload by type, so one Python function serves all of them.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from fastbee.web.errors import JavaError
from fastbee.web.text import format_placeholder, java_is_whitespace, java_str, java_trim


def nvl(value: Any, default: Any) -> Any:
    return value if value is not None else default


def isNull(value: Any) -> bool:
    return value is None


def isNotNull(value: Any) -> bool:
    return value is not None


def isEmpty(value: Any) -> bool:
    """The overloads for String, Object[], Collection and Map."""
    if value is None:
        return True
    if isinstance(value, str):
        return java_trim(value) == ""
    if isinstance(value, (list, tuple, set, frozenset, dict)):
        return len(value) == 0
    raise TypeError(f"StringUtils.isEmpty has no overload for {type(value).__name__}")


def isNotEmpty(value: Any) -> bool:
    return not isEmpty(value)


def trim(value: str | None) -> str:
    return "" if value is None else java_trim(value)


def hasText(value: str | None) -> bool:
    if value is None or value == "":
        return False
    return any(not java_is_whitespace(char) for char in value)


def format(template: str | None, *params: Any) -> str | None:
    """StringUtils.format: Hutool's {} placeholders, each taking the next argument."""
    if not params or isEmpty(template):
        return template
    return format_placeholder(template, *params)


def isBlank(value: str | None) -> bool:
    """org.apache.commons.lang3.StringUtils.isBlank, which this class inherits."""
    if value is None or value == "":
        return True
    return all(java_is_whitespace(char) for char in value)


def isNotBlank(value: str | None) -> bool:
    return not isBlank(value)


ASTERISK = "*"


def hide(value: str | None, startInclude: int, endExclude: int) -> str | None:  # noqa: N802, A002
    """StringUtils.hide: the characters between the two indexes replaced with asterisks.  An empty
    (trim) value, a start past the end, or a start after the end answers null."""
    if isEmpty(value):
        return None
    strLength = len(value)
    if startInclude > strLength:
        return None
    if endExclude > strLength:
        endExclude = strLength
    if startInclude > endExclude:
        # 如果起始位置大于结束位置，不替换
        return None
    chars = []
    for i in range(strLength):
        if startInclude <= i < endExclude:
            chars.append(ASTERISK)
        else:
            chars.append(value[i])
    return "".join(chars)


def substring(value: str | None, start: int, end: int) -> str:
    if value is None:
        return ""
    if end < 0:
        end = len(value) + end
    if start < 0:
        start = len(value) + start
    if end > len(value):
        end = len(value)
    if start > end:
        return ""
    return value[max(start, 0) : max(end, 0)]


# ---- org.apache.commons.lang3.StringUtils, which the Java class extends


def capitalize(text: str | None) -> str | None:
    """capitalize: the first character to title case; null and empty stay as they are."""
    if isEmpty(text):
        return text
    first = text[0]
    upper = first.upper()
    return text if len(upper) != 1 else upper + text[1:]


def padl(value: Any, size: int, char: str = "0") -> str:
    """padl(Number, size) and padl(String, size, char): left-filled with the character up to size;
    a longer text keeps only its last size characters."""
    if value is None:
        text = ""
    elif isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value)
    return text.rjust(size, char) if len(text) <= size else text[len(text) - size :]


def equals(left: Any, right: Any) -> bool:
    """equals: both null is equal, one null is not, anything else compares as Java's equals."""
    if left is None or right is None:
        return left is None and right is None
    return left == right


def split(value: str | None, separator_chars: str | None) -> list[str] | None:
    """org.apache.commons.lang3.StringUtils.split(str, separatorChars): on any one of the
    characters, literal, with empty pieces kept; whitespace when no characters are given."""
    if value is None:
        return None
    if separator_chars is None:
        return value.split() or [""]
    if separator_chars == "":
        return [value]
    return re.split("[" + re.escape(separator_chars) + "]", value)


def endsWith(value: str | None, suffix: str | None) -> bool:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.endsWith: false when either side is null."""
    return value is not None and suffix is not None and value.endswith(suffix)


def endsWithIgnoreCase(value: str | None, suffix: str | None) -> bool:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.endsWithIgnoreCase: false when either side is null."""
    return value is not None and suffix is not None and value.lower().endswith(suffix.lower())


def startsWithIgnoreCase(value: str | None, prefix: str | None) -> bool:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.startsWithIgnoreCase: false when either side is null."""
    return value is not None and prefix is not None and value.lower().startswith(prefix.lower())


def substringBefore(value: str | None, separator: str) -> str | None:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.substringBefore: the part before the first separator,
    the whole string when there is none."""
    if value is None:
        return None
    return value.split(separator, 1)[0]


def substringAfter(value: str | None, separator: str | None) -> str | None:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.substringAfter: the part after the first separator;
    an empty separator is found at the start (the whole text), no separator found or a null
    separator give "", a null or empty text itself."""
    if not value:
        return value
    if separator is None:
        return ""
    if not separator:
        return value
    return value.split(separator, 1)[1] if separator in value else ""


def substringAfterLast(value: str | None, separator: str | None) -> str | None:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.substringAfterLast: the part after the last
    separator; "" when the separator is null, empty or not found, a null or empty text itself."""
    if not value:
        return value
    if not separator:
        return ""
    return value.rsplit(separator, 1)[1] if separator in value else ""


def join(items: Any, separator: str | None) -> str | None:
    """org.apache.commons.lang3.StringUtils.join(Iterable, separator): a null item writes nothing,
    a null separator nothing between; null for a null iterable, "" for an empty one."""
    if items is None:
        return None
    pieces = ["" if item is None else java_str(item) for item in items]
    if not pieces:
        return ""
    if len(pieces) == 1:
        return pieces[0]
    return (separator if separator is not None else "").join(pieces)


def isNumeric(value: str | None) -> bool:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.isNumeric: Character.isDigit throughout (Unicode
    decimal digits), and at least one."""
    if not value:
        return False
    return all(unicodedata.category(ch) == "Nd" for ch in value)


def stripEnd(value: str | None, strip_chars: str | None) -> str | None:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.stripEnd: the trailing characters of the set, or
    trailing whitespace when no set is given."""
    if value is None:
        return None
    end = len(value)
    while end > 0:
        char = value[end - 1]
        if strip_chars is None:
            if not java_is_whitespace(char):
                break
        elif not strip_chars or char not in strip_chars:  # an empty set strips nothing
            break
        end -= 1
    return value[:end]


def equalsAny(text: Any, *others: Any) -> bool:
    """equalsAny: whether text equals one of the others."""
    if not others or text is None:
        return False
    return any(equals(text, other) for other in others)


def startsWithAny(sequence: str | None, *search: str | None) -> bool:
    """startsWithAny: case-sensitive, null-safe."""
    if not search or sequence is None:
        return False
    return any(prefix is not None and sequence.startswith(prefix) for prefix in search)


def replaceEach(text: str | None, search: list[str | None], replacement: list[str | None]) -> str | None:
    """replaceEach: at each step the earliest match of any search string is replaced, and the text
    that was put in is not searched again (the non-recursive form)."""
    if not text or not search or not replacement:
        return text
    if len(search) != len(replacement):
        raise ValueError(f"Search and Replace array lengths don't match: {len(search)} vs {len(replacement)}")
    exhausted = [False] * len(search)

    def next_match(start: int) -> tuple[int, int]:
        best, index = -1, -1
        for i, item in enumerate(search):
            if exhausted[i] or isEmpty(
                item
            ):  # an empty search string is skipped, an empty replacement applies
                continue
            found = text.find(item, start)
            if found < 0:
                exhausted[i] = True
            elif best < 0 or found < best:
                best, index = found, i
        return best, index

    out, position = [], 0
    found, index = next_match(0)
    while found >= 0:
        out.append(text[position:found])
        out.append(replacement[index])
        position = found + len(search[index])
        found, index = next_match(position)
    out.append(text[position:])
    return "".join(out)


def ishttp(link: str | None) -> bool:
    """ishttp: a link that starts with http:// or https://."""
    from fastbee.app.common.constant.constants import HTTP, HTTPS

    return startsWithAny(link, HTTP, HTTPS)


# ---------------------------------------------------------------- String.replaceFirst / replaceAll

_ILLEGAL_ARGUMENT = "java.lang.IllegalArgumentException"


def _expanded(replacement: str, match: re.Match) -> str:
    """The replacement string as java.util.regex.Matcher reads it: $1 or ${name} is a group, a
    backslash quotes the character after it."""
    out, index = [], 0
    while index < len(replacement):
        char = replacement[index]
        if char == "\\":
            if index + 1 >= len(replacement):
                raise JavaError("Illegal/unsupported escape sequence", _ILLEGAL_ARGUMENT)
            out.append(replacement[index + 1])
            index += 2
        elif char == "$":
            index += 1
            if replacement[index : index + 1] == "{":
                end = replacement.index("}", index)
                name, index = replacement[index + 1 : end], end + 1
            else:
                end = index
                while end < len(replacement) and replacement[end].isascii() and replacement[end].isdigit():
                    end += 1
                if end == index:
                    raise JavaError("Illegal group reference", _ILLEGAL_ARGUMENT)
                name, index = int(replacement[index:end]), end
            try:
                group = match.group(name)
            except (IndexError, re.error):
                raise JavaError("No group", _ILLEGAL_ARGUMENT) from None
            out.append(java_str(group))
        else:
            out.append(char)
            index += 1
    return "".join(out)


def replace(text: str | None, search: str | None, replacement: str | None) -> str | None:  # noqa: A001
    """replace: every occurrence of the search text replaced, literally; no search text leaves the
    text as it is, a null replacement removes."""
    if text is None or not search:
        return text
    return text.replace(search, replacement if replacement is not None else "")


def removeStart(text: str | None, prefix: str | None) -> str | None:  # noqa: N802
    """removeStart: the text without that start, when it starts with it."""
    if text is None or not prefix or not text.startswith(prefix):
        return text
    return text[len(prefix) :]


def substringBetween(text: str | None, open_: str | None, close: str | None) -> str | None:  # noqa: A002
    """substringBetween: the text between the first open tag and the close tag after it."""
    if text is None or not open_ or not close:
        return None
    start = text.find(open_)
    if start == -1:
        return None
    end = text.find(close, start + len(open_))
    if end == -1:
        return None
    return text[start + len(open_) : end]


def replaceAll(text: str | None, regex: str | None, replacement: str | None) -> str:  # noqa: N802
    """String.replaceAll: every match of the regex replaced."""
    return replaceFirst(text, regex, replacement, all=True)


def replaceFirst(text: str | None, regex: str | None, replacement: str | None, *, all: bool = False) -> str:  # noqa: N802
    """String.replaceFirst (or replaceAll with all=True).  A null text, regex or replacement is a
    NullPointerException; a regex Java refuses is a PatternSyntaxException."""
    if text is None or regex is None or replacement is None:
        raise JavaError(None)
    try:
        pattern = re.compile(regex)
    except re.error as failure:
        raise JavaError(str(failure), "java.util.regex.PatternSyntaxException") from None
    if all:
        return pattern.sub(lambda match: _expanded(replacement, match), text)
    match = pattern.search(text)
    if match is None:
        return text
    return text[: match.start()] + _expanded(replacement, match) + text[match.end() :]


# ---------------------------------------------------------------- FastBee's own containsAny


def containsAny(collection: Any, *array: str | None) -> bool:  # noqa: N802
    """StringUtils.containsAny(Collection<String>, String...): false when either is empty or
    null, else whether the collection holds any of the strings."""
    if isEmpty(collection) or isEmpty(array):
        return False
    return any(str(item) in collection for item in array)


def containsAnyIgnoreCase(cs: Any, *search: str | None) -> bool:  # noqa: N802
    """StringUtils.containsAnyIgnoreCase(CharSequence, CharSequence...): false when either is
    empty or null, else whether the text holds any of the searches, case ignored."""
    if isEmpty(cs) or isEmpty(search):
        return False
    return any(_containsIgnoreCase(java_str(cs), item) for item in search)


def _containsIgnoreCase(text: str, search: str | None) -> bool:
    """org.apache.commons.lang3.StringUtils.containsIgnoreCase: two characters match when equal,
    or equal in upper case, or equal in lower case."""
    if search is None:
        return False
    if len(search) == 0:
        return True
    if len(search) > len(text):
        return False
    for start in range(len(text) - len(search) + 1):
        window = text[start : start + len(search)]
        if all(_same(one, two) for one, two in zip(window, search)):
            return True
    return False


def _same(left: str, right: str) -> bool:
    return left == right or left.upper() == right.upper() or left.lower() == right.lower()


def containsIgnoreCase(cs: Any, search: str | None) -> bool:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.containsIgnoreCase(CharSequence, CharSequence)."""
    if cs is None or search is None:
        return False
    return _containsIgnoreCase(java_str(cs), search)


def equalsAnyIgnoreCase(string: str | None, *search: str | None) -> bool:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.equalsAnyIgnoreCase(CharSequence, CharSequence...):
    null equals nothing, not even null."""
    if search and string is not None:
        for item in search:
            if item is not None and string.lower() == item.lower():
                return True
    return False


def uncapitalize(string: str | None) -> str | None:  # noqa: N802
    """org.apache.commons.lang3.StringUtils.uncapitalize: the first character to lower case; null
    and empty stay as they are."""
    if isEmpty(string):
        return string
    first = string[0]
    lower = first.lower()
    return string if len(lower) != 1 else lower + string[1:]


def convertToCamelCase(name: str | None) -> str:  # noqa: N802
    """StringUtils.convertToCamelCase: user_name -> UserName, the parts split on underscores with
    their first letter in upper case and the rest in lower case."""
    if isEmpty(name):
        return ""
    if "_" not in name:
        return name[0].upper() + name[1:]
    return "".join(part[0].upper() + part[1:].lower() for part in name.split("_") if part)


def toCamelCase(s: str | None) -> str | None:  # noqa: N802
    """StringUtils.toCamelCase: user_name -> userName; a name without underscore is returned as
    is, null as null."""
    if s is None:
        return None
    if "_" not in s:
        return s
    out: list[str] = []
    upper_case = False
    for c in s.lower():
        if c == "_":
            upper_case = True
        elif upper_case:
            out.append(c.upper())
            upper_case = False
        else:
            out.append(c)
    return "".join(out)
