"""Spring MVC's handler lookup, as RequestMappingInfoHandlerMapping does it in Spring 5.3.39.

Measured on the Java oracle (tests/test_router.py compares the verdicts with the live server):

- Patterns are Ant paths made of literal and ``{variable}`` segments.  A pattern without a
  trailing slash also answers a path that ends with one (``/system/user/list/``); the reverse
  does not hold (``GET /system/user`` is not answered by ``/system/user/``).
- When several patterns fit, the one with fewer variables wins, then the longer one.
- HEAD is answered by the GET handler.  OPTIONS never reaches a handler: Spring answers it
  itself, with an Allow header naming every method mapped at the path plus OPTIONS, in the
  order of the HttpMethod enum.
- A path that fits no pattern is 404; a method with no handler at a path is
  "Request method 'X' not supported".
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

METHOD_ORDER = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE")
ALL_METHODS = tuple(method for method in METHOD_ORDER if method != "TRACE")


@dataclass(frozen=True)
class Match:
    endpoint: Any
    variables: dict[str, str]
    pattern: str = ""  # the pattern that matched: HandlerMapping.BEST_MATCHING_PATTERN_ATTRIBUTE


class NotFound(Exception):
    """No handler is mapped at the path: Spring Boot's 404 page answers."""


class MethodNotAllowed(Exception):
    """The path has handlers, none for this method."""

    def __init__(self, method: str, allowed: list[str]):
        super().__init__(method)
        self.method = method
        self.allowed = allowed


@dataclass(frozen=True)
class Options:
    allowed: list[str]


def tokens(path: str) -> list[str]:
    """AntPathMatcher.tokenizePath: split on "/" and drop the empty tokens."""
    return [token for token in path.split("/") if token]


def fit(pattern: str, path: str) -> dict[str, str] | None:
    """The URI variables when the pattern matches the path, else None."""
    expected, actual = tokens(pattern), tokens(path)
    if len(expected) != len(actual):
        return None
    variables: dict[str, str] = {}
    for name, segment in zip(expected, actual):
        if name.startswith("{") and name.endswith("}"):
            variables[name[1:-1].split(":", 1)[0]] = segment
        elif name != segment:
            return None
    if pattern.endswith("/") and not path.endswith("/"):  # only the slash at the end of the path is optional
        return None
    return variables


def specificity(pattern: str) -> tuple[int, int, int, str]:
    """AntPathComparator's sort key, smaller is better: fewer variables and wildcards, longer path."""
    variables = sum(token.startswith("{") for token in tokens(pattern))
    return (variables + pattern.count("*"), -len(pattern), pattern.count("*"), pattern)


class Router:
    def __init__(self, endpoints: Iterable[Any] = ()):
        self._routes: list[tuple[str, Any]] = []  # (pattern, endpoint), in registration order
        for endpoint in endpoints:
            self.add(endpoint)

    def add(self, endpoint: Any) -> None:
        for pattern in endpoint.paths:
            self._routes.append((pattern, endpoint))

    def resolve(self, method: str, path: str) -> Match | Options:
        """The handler Spring would pick for the request."""
        hits: list[tuple[str, Any, dict[str, str]]] = []
        for pattern, endpoint in self._routes:
            variables = fit(pattern, path)
            if variables is not None:
                hits.append((pattern, endpoint, variables))
        if not hits:
            raise NotFound
        if method == "OPTIONS":
            return Options(allowed(hits))
        wanted = "GET" if method == "HEAD" else method
        matching = [hit for hit in hits if not hit[1].methods or wanted in hit[1].methods]
        if not matching:
            raise MethodNotAllowed(method, allowed(hits))
        pattern, endpoint, variables = min(matching, key=lambda hit: specificity(hit[0]))
        return Match(endpoint, variables, pattern)


def allowed(hits: Iterable[tuple[str, Any, dict[str, str]]]) -> list[str]:
    methods = {method for _, endpoint, _ in hits for method in endpoint.methods}
    if not methods:
        methods = set(ALL_METHODS)
    if "GET" in methods:
        methods.add("HEAD")
    methods.add("OPTIONS")
    return [method for method in METHOD_ORDER if method in methods]


def ant_match(pattern: str, path: str) -> bool:
    """AntPathMatcher.match for any Ant pattern: ``?`` one character, ``*`` within a segment,
    ``**`` any run of segments.  Spring Security matches its URL rules and the XSS filter its URL
    patterns with this."""
    patt, text = tokens(pattern), tokens(path)
    start, end = 0, len(patt) - 1
    first, last = 0, len(text) - 1
    while start <= end and first <= last:  # everything before the first **
        if patt[start] == "**":
            break
        if not _segment(patt[start]).fullmatch(text[first]):
            return False
        start, first = start + 1, first + 1
    if first > last:  # the path ran out
        if start > end:
            return pattern.endswith("/") == path.endswith("/")
        if start == end and patt[start] == "*" and path.endswith("/"):
            return True
        return all(token == "**" for token in patt[start : end + 1])
    if start > end:  # the pattern ran out
        return False
    while start <= end and first <= last:  # everything after the last **
        if patt[end] == "**":
            break
        if not _segment(patt[end]).fullmatch(text[last]):
            return False
        end, last = end - 1, last - 1
    if first > last:
        return all(token == "**" for token in patt[start : end + 1])
    while start != end and first <= last:  # the text between two ** must contain the pattern between them
        following = next((index for index in range(start + 1, end + 1) if patt[index] == "**"), -1)
        if following == start + 1:  # **/**
            start += 1
            continue
        span, window = following - start - 1, last - first + 1
        if span > window:
            return False
        found = next(
            (
                offset
                for offset in range(window - span + 1)
                if all(_segment(patt[start + j + 1]).fullmatch(text[first + offset + j]) for j in range(span))
            ),
            -1,
        )
        if found == -1:
            return False
        start, first = following, found + span
    return all(token == "**" for token in patt[start : end + 1])


@lru_cache(maxsize=None)
def _segment(pattern: str) -> re.Pattern[str]:
    """AntPathStringMatcher: literal characters, ``?`` and ``*``, and ``{variable}`` for a run of characters."""
    parts = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char in "?*":
            parts.append("[^/]" if char == "?" else "[^/]*")
        elif char == "{":
            close = pattern.index("}", index)
            parts.append(pattern[index + 1 : close].partition(":")[2] or "[^/]*?")
            index = close
        else:
            parts.append(re.escape(char))
        index += 1
    return re.compile("".join(parts))
