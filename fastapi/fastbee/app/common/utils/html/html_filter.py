r"""com.fastbee.common.utils.html.HTMLFilter (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/html/HTMLFilter.java).

An XSS whitelist filter, ported step by step (escapeComments, balanceHTML, checkTags,
processRemoveBlanks; validateEntities stays commented out of filter as in the source). Engine
notes for byte-identical output, all verified against JDK 8 and tests/oracle/HtmlFilterOracle.java:

- Java's CASE_INSENSITIVE without UNICODE_CASE folds ASCII only, and the SI patterns hold no
  literal letters, so `[a-z0-9]` widens to `[a-zA-Z0-9]` and no IGNORECASE flag is used (Python's
  IGNORECASE would also accept ſ/k-style folds that Java rejects). `\s` and `\d` run under
  re.ASCII, which is Java's default; DOTALL carries over unchanged.
- Python's `$` is not Java's `$`, so every Java `$` below is _JAVA_DOLLAR: Pattern.Dollar
  (non-MULTILINE, JDK 8) also matches right before a final \\r, \\n (unless a \\r precedes it),
  \\u0085, \\u2028 or \\u2029, and two positions before a final \\r\\n.
- appendReplacement/quoteReplacement insert matched text literally; replaceAll group references
  are written Python-style (`\\g<1>` for Java's `$1`). No pattern needs \\ or $ escapes on the
  replacement side: the static patterns use only quoted or constant replacements.
- Java Strings are UTF-16 code units, Python strs are code points: every anchor in these patterns
  is ASCII, so group spans come out identical, and chr() keeps Java's (char) truncation to 16
  bits (a lone surrogate unit can result, exactly as in Java).
- String.toLowerCase() in processTag is the JVM default locale's; the matched names are
  [a-zA-Z0-9]+, which every locale lowercases alike except tr/az (I -> ı there), and this JVM runs
  zh_CN.

checkTags closes unclosed tags in java.util.HashMap iteration order (java_hash_order). With the
default whitelist the counted tags are a, b, strong, i, em — img self-closes — so the map holds at
most 5 keys and its table stays at the initial capacity 16 (Java resizes only past 12 entries);
the conf constructor can whitelist more tags, and java_hash_order doubles the capacity exactly as
HashMap does.
"""

from __future__ import annotations

import re
from builtins import chr as _builtin_chr

from fastbee.web.jackson import java_hash_order
from fastbee.web.text import java_parse_int, java_substring

# regex flag union representing /si modifiers in php: CASE_INSENSITIVE is folded into the
# [a-zA-Z0-9] classes (see the module docstring)
REGEX_FLAGS_SI = re.ASCII | re.DOTALL

# Java `$` (Pattern.Dollar, non-MULTILINE, JDK 8): end of input, before a final \r \n (not after
# \r) \u0085 \u2028 \u2029, or before a final \r\n pair. Python `$` only knows the bare-\n case.
_JAVA_DOLLAR = r"(?:\Z|(?=\n\Z)(?<!\r)|(?=\r\Z)|(?=[\u0085\u2028\u2029]\Z)|(?=\r\n\Z))"

P_COMMENTS = re.compile(r"<!--(.*?)-->", re.DOTALL)
P_COMMENT = re.compile(r"^!--(.*)--" + _JAVA_DOLLAR, REGEX_FLAGS_SI)
P_TAGS = re.compile(r"<(.*?)>", re.DOTALL)
P_END_TAG = re.compile(r"^/([a-zA-Z0-9]+)", REGEX_FLAGS_SI)
P_START_TAG = re.compile(r"^([a-zA-Z0-9]+)(.*?)(/?)" + _JAVA_DOLLAR, REGEX_FLAGS_SI)
P_QUOTED_ATTRIBUTES = re.compile(r"([a-zA-Z0-9]+)=([\"'])(.*?)\2", REGEX_FLAGS_SI)
P_UNQUOTED_ATTRIBUTES = re.compile(r"([a-zA-Z0-9]+)(=)([^\"\s']+)", REGEX_FLAGS_SI)
P_PROTOCOL = re.compile(r"^([^:]+):", REGEX_FLAGS_SI)
P_ENTITY = re.compile(r"&#(\d+);?", re.ASCII)
P_ENTITY_UNICODE = re.compile(r"&#x([0-9a-f]+);?")
P_ENCODE = re.compile(r"%([0-9a-f]{2});?")
P_VALID_ENTITIES = re.compile(r"&([^&;]*)(?=(;|&|" + _JAVA_DOLLAR + r"))")
P_VALID_QUOTES = re.compile(r"(>|^)([^<]+?)(<|" + _JAVA_DOLLAR + r")", re.DOTALL)
P_END_ARROW = re.compile(r"^>")
P_BODY_TO_END = re.compile(r"<([^>]*?)(?=<|" + _JAVA_DOLLAR + r")")
P_XML_CONTENT = re.compile(r"(^|>)([^<]*?)(?=>)")
P_STRAY_LEFT_ARROW = re.compile(r"<([^>]*?)(?=<|" + _JAVA_DOLLAR + r")")
P_STRAY_RIGHT_ARROW = re.compile(r"(^|>)([^<]*?)(?=>)")
P_AMP = re.compile(r"&")
P_QUOTE = re.compile(r"\"")
P_LEFT_ARROW = re.compile(r"<")
P_RIGHT_ARROW = re.compile(r">")
P_BOTH_ARROWS = re.compile(r"<>")

# @xxx could grow large... maybe use sesat's ReferenceMap
P_REMOVE_PAIR_BLANKS: dict[str, re.Pattern[str]] = {}
P_REMOVE_SELF_BLANKS: dict[str, re.Pattern[str]] = {}


def chr(decimal: int) -> str:
    """String.valueOf((char) decimal): the low 16 bits, as Java's char cast keeps."""
    return _builtin_chr(decimal & 0xFFFF)


def htmlSpecialChars(s: str) -> str:
    result = s
    result = regexReplace(P_AMP, "&amp;", result)
    result = regexReplace(P_QUOTE, "&quot;", result)
    result = regexReplace(P_LEFT_ARROW, "&lt;", result)
    result = regexReplace(P_RIGHT_ARROW, "&gt;", result)
    return result


def regexReplace(regex_pattern: re.Pattern[str], replacement: str, s: str) -> str:
    """Matcher.replaceAll; the replacement template uses Python's \\g<n> for Java's $n. The loop
    is Java's find(): after a zero-width match it continues one position past it, where Python's
    re.sub would retry the same position and match again there (visible on inputs like '>>' with
    P_STRAY_RIGHT_ARROW). Only this helper can meet zero-width matches: the other patterns all
    begin with a required character."""
    parts: list[str] = []
    last = 0
    search = 0
    while search <= len(s):
        m = regex_pattern.search(s, search)
        if m is None:
            break
        parts.append(s[last : m.start()])
        parts.append(m.expand(replacement))
        last = m.end()
        search = m.end() + 1 if m.start() == m.end() else m.end()
    parts.append(s[last:])
    return "".join(parts)


def _replace_each(pattern: re.Pattern[str], s: str, replacement) -> str:
    """The while (m.find()) m.appendReplacement(buf, quoteReplacement(...)) loop: each match is
    replaced by the literal the callback returns."""
    parts: list[str] = []
    last = 0
    for m in pattern.finditer(s):
        parts.append(s[last : m.start()])
        parts.append(replacement(m))
        last = m.end()
    parts.append(s[last:])
    return "".join(parts)


def _decode_int(text: str) -> int:
    """Integer.decode of the digits P_ENTITY matched: a leading 0 makes it octal (&#010; is
    backspace, &#019; throws with the stripped text), and int overflow throws."""
    if len(text) > 1 and text[0] == "0":
        return java_parse_int(text[1:], 8)
    return java_parse_int(text, 10)


def inArray(s: str, array) -> bool:
    return any(item is not None and item == s for item in array)


class HTMLFilter:
    """set of allowed html elements, along with allowed attributes for each element: vAllowed."""

    def __init__(self, conf: dict | None = None):
        if conf is None:
            self.vAllowed = {
                "a": ["href", "target"],
                "img": ["src", "width", "height", "alt"],
                "b": [],
                "strong": [],
                "i": [],
                "em": [],
            }
            self.vSelfClosingTags = ["img"]
            self.vNeedClosingTags = ["a", "b", "strong", "i", "em"]
            self.vDisallowed: list[str] = []
            self.vAllowedProtocols = ["http", "mailto", "https"]  # no ftp.
            self.vProtocolAtts = ["src", "href"]
            self.vRemoveBlanks = ["a", "b", "strong", "i", "em"]
            self.vAllowedEntities = ["amp", "gt", "lt", "quot"]
            self.stripComment = True
            # the Java field is `encodeQuotes` too; Python cannot hold the boolean and the
            # encodeQuotes(s) method under one name, so the flag carries a suffix
            self.encodeQuotesFlag = True
            self.alwaysMakeTags = False
        else:
            required = (
                "vAllowed",
                "vSelfClosingTags",
                "vNeedClosingTags",
                "vDisallowed",
                "vAllowedProtocols",
                "vProtocolAtts",
                "vRemoveBlanks",
                "vAllowedEntities",
            )
            for key in required:
                assert key in conf, (
                    f"configuration requires {key}"
                )  # a Java assert: off in the JVM by default
            self.vAllowed = conf["vAllowed"]
            self.vSelfClosingTags = conf["vSelfClosingTags"]
            self.vNeedClosingTags = conf["vNeedClosingTags"]
            self.vDisallowed = conf["vDisallowed"]
            self.vAllowedProtocols = conf["vAllowedProtocols"]
            self.vProtocolAtts = conf["vProtocolAtts"]
            self.vRemoveBlanks = conf["vRemoveBlanks"]
            self.vAllowedEntities = conf["vAllowedEntities"]
            self.stripComment = conf.get("stripComment", True)
            self.encodeQuotesFlag = conf.get("encodeQuotes", True)
            self.alwaysMakeTags = conf.get("alwaysMakeTags", True)
        # counts of open tags for each (allowable) html element; the dict's insertion order is the
        # HashMap's put order, which java_hash_order turns into Java's iteration order
        self.vTagCounts: dict[str, int] = {}

    def reset(self) -> None:
        self.vTagCounts.clear()

    def filter(self, input: str) -> str:
        self.reset()
        s = input

        s = self.escapeComments(s)

        s = self.balanceHTML(s)

        s = self.checkTags(s)

        s = self.processRemoveBlanks(s)

        # s = self.validateEntities(s)

        return s

    def isAlwaysMakeTags(self) -> bool:
        return self.alwaysMakeTags

    def isStripComments(self) -> bool:
        return self.stripComment

    def escapeComments(self, s: str) -> str:
        # only the first comment is rewritten (Java calls m.find() once)
        m = P_COMMENTS.search(s)
        if m:
            s = s[: m.start()] + "<!--" + htmlSpecialChars(m.group(1)) + "-->" + s[m.end() :]
        return s

    def balanceHTML(self, s: str) -> str:
        if self.alwaysMakeTags:
            # try and form html
            s = regexReplace(P_END_ARROW, "", s)
            # 不追加结束标签
            s = regexReplace(P_BODY_TO_END, r"<\g<1>>", s)
            s = regexReplace(P_XML_CONTENT, r"\g<1><\g<2>", s)
        else:
            # escape stray brackets
            s = regexReplace(P_STRAY_LEFT_ARROW, r"&lt;\g<1>", s)
            s = regexReplace(P_STRAY_RIGHT_ARROW, r"\g<1>\g<2>&gt;<", s)
            # the last regexp causes '<>' entities to appear (we need to do a lookahead assertion
            # so that the last bracket can be used in the next pass of the regexp)
            s = regexReplace(P_BOTH_ARROWS, "", s)
        return s

    def checkTags(self, s: str) -> str:
        parts: list[str] = []
        last = 0
        for m in P_TAGS.finditer(s):
            parts.append(s[last : m.start()])
            parts.append(self.processTag(m.group(1)))
            last = m.end()
        parts.append(s[last:])
        buf = "".join(parts)

        # these get tallied in processTag (remember to reset before subsequent calls to filter)
        for key in java_hash_order(list(self.vTagCounts)):
            buf += f"</{key}>" * self.vTagCounts[key]
        return buf

    def processRemoveBlanks(self, s: str) -> str:
        result = s
        for tag in self.vRemoveBlanks:
            if tag not in P_REMOVE_PAIR_BLANKS:
                P_REMOVE_PAIR_BLANKS[tag] = re.compile("<" + tag + r"(\s[^>]*)?></" + tag + ">", re.ASCII)
            result = regexReplace(P_REMOVE_PAIR_BLANKS[tag], "", result)
            if tag not in P_REMOVE_SELF_BLANKS:
                P_REMOVE_SELF_BLANKS[tag] = re.compile("<" + tag + r"(\s[^>]*)?/>", re.ASCII)
            result = regexReplace(P_REMOVE_SELF_BLANKS[tag], "", result)
        return result

    def processTag(self, s: str) -> str:
        # ending tags
        m = P_END_TAG.match(s)
        if m:
            name = m.group(1).lower()
            if self.allowed(name):
                if not inArray(name, self.vSelfClosingTags):
                    if name in self.vTagCounts:
                        self.vTagCounts[name] -= 1
                        return "</" + name + ">"

        # starting tags
        m = P_START_TAG.match(s)
        if m:
            name = m.group(1).lower()
            body = m.group(2)
            ending = m.group(3)

            if self.allowed(name):
                params: list[str] = []

                paramNames: list[str] = []
                paramValues: list[str] = []
                for m2 in P_QUOTED_ATTRIBUTES.finditer(body):
                    paramNames.append(m2.group(1))  # ([a-zA-Z0-9]+)
                    paramValues.append(m2.group(3))  # (.*?)
                for m3 in P_UNQUOTED_ATTRIBUTES.finditer(body):
                    paramNames.append(m3.group(1))  # ([a-zA-Z0-9]+)
                    paramValues.append(m3.group(3))  # ([^"\s']+)

                for ii in range(len(paramNames)):
                    paramName = paramNames[ii].lower()
                    paramValue = paramValues[ii]

                    if self.allowedAttribute(name, paramName):
                        if inArray(paramName, self.vProtocolAtts):
                            paramValue = self.processParamProtocol(paramValue)
                        params.append(f' {paramName}=\\"{paramValue}\\"')

                if inArray(name, self.vSelfClosingTags):
                    ending = " /"

                if inArray(name, self.vNeedClosingTags):
                    ending = ""

                if ending is None or len(ending) < 1:
                    self.vTagCounts[name] = self.vTagCounts.get(name, 0) + 1
                else:
                    ending = " /"
                return "<" + name + "".join(params) + ending + ">"
            return ""

        # comments
        m = P_COMMENT.match(s)
        if not self.stripComment and m:
            return "<" + m.group(0) + ">"

        return ""

    def processParamProtocol(self, s: str) -> str:
        s = self.decodeEntities(s)
        m = P_PROTOCOL.match(s)
        if m:
            protocol = m.group(1)
            if not inArray(protocol, self.vAllowedProtocols):
                # bad protocol, turn into local anchor link instead
                s = "#" + java_substring(s, len(protocol) + 1)
                if s.startswith("#//"):
                    s = "#" + java_substring(s, 3)
        return s

    def decodeEntities(self, s: str) -> str:
        s = _replace_each(P_ENTITY, s, lambda m: chr(_decode_int(m.group(1))))
        s = _replace_each(P_ENTITY_UNICODE, s, lambda m: chr(java_parse_int(m.group(1), 16)))
        s = _replace_each(P_ENCODE, s, lambda m: chr(java_parse_int(m.group(1), 16)))
        return self.validateEntities(s)

    def validateEntities(self, s: str) -> str:
        # validate entities throughout the string
        buf = _replace_each(P_VALID_ENTITIES, s, lambda m: self.checkEntity(m.group(1), m.group(2)))
        return self.encodeQuotes(buf)

    def encodeQuotes(self, s: str) -> str:
        # 不替换双引号为&quot;，防止json格式无效: the FastBee edit replaced the original
        # regexReplace(P_QUOTE, "&quot;", two), so the rewrite of one+two+three is an identity
        if self.encodeQuotesFlag:
            return _replace_each(P_VALID_QUOTES, s, lambda m: m.group(1) + m.group(2) + m.group(3))
        return s

    def checkEntity(self, preamble: str, term: str) -> str:
        return "&" + preamble if term == ";" and self.isValidEntity(preamble) else "&amp;" + preamble

    def isValidEntity(self, entity: str) -> bool:
        return inArray(entity, self.vAllowedEntities)

    def allowed(self, name: str) -> bool:
        return (not self.vAllowed or name in self.vAllowed) and not inArray(name, self.vDisallowed)

    def allowedAttribute(self, name: str, param_name: str) -> bool:
        return self.allowed(name) and (not self.vAllowed or param_name in self.vAllowed[name])
