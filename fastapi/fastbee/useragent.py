"""eu.bitwalker.useragentutils:UserAgentUtils 1.21, the part of the login path that names the
browser and the operating system: `UserAgent.parseUserAgentString(header).getBrowser().getName()`
and `.getOperatingSystem().getName()`.

The algorithm, as read from the jar's bytecode (javap -c -p on UserAgent, Browser,
OperatingSystem, Utils):

- `UserAgent.<init>(String)` lowercases the whole header with `String.toLowerCase()` (a null
  header stays null), parses the browser from the lowercased string, and parses the operating
  system only when the browser is not `BOT` - for a bot the OS is `UNKNOWN`.
- `Browser.parseUserAgentLowercaseString` / `OperatingSystem.parseUserAgentLowercaseString`: a
  null string is `UNKNOWN`; otherwise the first hit wins, walking the top-level constants in
  declaration order.
- `checkUserAgentLowercase` (identical shape in both enums): when one of the node's aliases is
  contained in the string (`Utils.contains` - plain substring search, a null token list matches
  nothing), the children are tried first in declaration order; when none of them matched, the
  node itself matches unless one of its excludeList tokens is contained.
- `getName()` returns the constant's `name` field. No regular expression takes part in any of
  this: the library's Patterns (SafariUtils, VersionFetcherFromMap, PatternBasedVersionFetcher,
  SequentialVersionFetcher) only feed version lookup, which these two calls never touch. So the
  Python side needs no regex engine at all, just substring search.

The trees with names, aliases and exclude lists come out of the jar itself via
`tools/gen_useragent_rules.py`, which dumps them by reflection into
`fastbee/resources/useragent-rules.json` - aliases and excludes exactly as the JVM lowercased
them at class initialization. Java lowercases the header with the JVM default locale; that equals
`str.lower()` for the strings that reach this code (no Turkish locale), which the corpus oracle
test asserts against the real jar.
"""

from __future__ import annotations

import json
from pathlib import Path

RULES = Path(__file__).resolve().parent / "resources" / "useragent-rules.json"


class _Constant:
    """A Browser or OperatingSystem enum constant: its name plus its matching rule."""

    def __init__(self, node: dict):
        self.name: str = node["name"]
        self._aliases: list[str] | None = node["aliases"]
        self._exclude: list[str] | None = node["exclude"]
        self.children: list[_Constant] = [_Constant(child) for child in node["children"]]

    def check_user_agent_lowercase(self, lowercased: str) -> _Constant | None:
        """Browser.checkUserAgentLowercase / OperatingSystem.checkUserAgentLowercase."""
        if not contains(lowercased, self._aliases):
            return None
        for child in self.children:
            matched = child.check_user_agent_lowercase(lowercased)
            if matched is not None:
                return matched
        if contains(lowercased, self._exclude):
            return None
        return self


def contains(lowercased: str, tokens: list[str] | None) -> bool:
    """Utils.contains: a null token list matches nothing; otherwise a plain substring search."""
    if tokens is None:
        return False
    return any(token in lowercased for token in tokens)


class UserAgent:
    """UserAgent: getBrowser() and getOperatingSystem() are the only members FastBee uses."""

    def __init__(self, browser: _Constant, operatingSystem: _Constant):
        self.browser = browser
        self.operatingSystem = operatingSystem


def _tree(nodes: list[dict]) -> list[_Constant]:
    return [_Constant(node) for node in nodes]


def _constant(roots: list[_Constant], name: str) -> _Constant:
    for node in _walk(roots):
        if node.name == name:
            return node
    raise AssertionError(f"no constant named {name!r}")


def _walk(nodes: list[_Constant]):
    for node in nodes:
        yield node
        yield from _walk(node.children)


_rules = json.loads(RULES.read_text(encoding="utf-8"))
_BROWSERS = _tree(_rules["browsers"])
_OPERATING_SYSTEMS = _tree(_rules["operatingSystems"])
BOT = _constant(_BROWSERS, "Robot/Spider")
UNKNOWN_BROWSER = _constant(_BROWSERS, "Unknown")
UNKNOWN_OS = _constant(_OPERATING_SYSTEMS, "Unknown")


def parse_user_agent_string(user_agent_string: str | None) -> UserAgent:
    """UserAgent.parseUserAgentString: the browser, and the OS unless the browser is a bot."""
    lowercased = None if user_agent_string is None else user_agent_string.lower()
    browser = parse_browser(lowercased)
    operatingSystem = UNKNOWN_OS if browser is BOT else parse_operating_system(lowercased)
    return UserAgent(browser, operatingSystem)


def parse_browser(lowercased: str | None) -> _Constant:
    """Browser.parseUserAgentLowercaseString: null is UNKNOWN, else first hit in declaration order."""
    if lowercased is None:
        return UNKNOWN_BROWSER
    for root in _BROWSERS:
        matched = root.check_user_agent_lowercase(lowercased)
        if matched is not None:
            return matched
    return UNKNOWN_BROWSER


def parse_operating_system(lowercased: str | None) -> _Constant:
    """OperatingSystem.parseUserAgentLowercaseString, same walk over the OS tree."""
    if lowercased is None:
        return UNKNOWN_OS
    for root in _OPERATING_SYSTEMS:
        matched = root.check_user_agent_lowercase(lowercased)
        if matched is not None:
            return matched
    return UNKNOWN_OS
