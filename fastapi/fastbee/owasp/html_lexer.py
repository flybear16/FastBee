"""org.owasp.html.HtmlLexer: the HTML tokenizer of the sanitizer.

``HtmlInputSplitter`` cuts the text into raw tokens (text, the start of a tag, the end of a tag,
attribute names and values, comments and the other things between ``<`` and ``>``), and
``HtmlLexer`` reclassifies them the way an HTML parser would: a word after a tag's name is an
attribute name, a word after ``=`` a value, a valueless attribute repeated as its own value.
Offsets count UTF-16 code units.
"""

from __future__ import annotations

from collections import deque
from enum import Enum
from typing import NamedTuple

from fastbee.owasp import html_text_escaping_mode, strings
from fastbee.owasp._java import is_letter, is_whitespace


class HtmlTokenType(Enum):
    ATTRNAME = 1
    ATTRVALUE = 2
    QMARKMETA = 3
    COMMENT = 4
    DIRECTIVE = 5
    UNESCAPED = 6
    QSTRING = 7
    TAGBEGIN = 8
    TAGEND = 9
    TEXT = 10
    IGNORABLE = 11
    SERVERCODE = 12


class HtmlToken(NamedTuple):
    start: int
    end: int
    type: HtmlTokenType

    def token_in_context_matches(self, context: str, s: str) -> bool:
        return self.end - self.start == len(s) and context.startswith(s, self.start)


def _reclassify(token: HtmlToken, type: HtmlTokenType) -> HtmlToken:
    return HtmlToken(token.start, token.end, type)


VALUELESS_ATTRIB_NAMES = frozenset(
    "checked compact declare defer disabled ismap multiple nohref noresize noshade nowrap readonly "
    "selected".split()
)
MIXED_CASE_FOREIGN_ATTRIBUTE_NAMES = frozenset(
    """attributeName attributeType baseFrequency baseProfile calcMode clipPathUnits contentScriptType
    defaultAction definitionURL diffuseConstant edgeMode externalResourcesRequired filterUnits
    focusHighlight gradientTransform gradientUnits initialVisibility kernelMatrix kernelUnitLength
    keyPoints keySplines keyTimes lengthAdjust limitingConeAngle markerHeight markerUnits markerWidth
    maskContentUnits maskUnits mediaCharacterEncoding mediaContentEncodings mediaSize mediaTime
    numOctaves pathLength patternContentUnits patternTransform patternUnits playbackOrder pointsAtX
    pointsAtY pointsAtZ preserveAlpha preserveAspectRatio primitiveUnits refX refY repeatCount
    repeatDur requiredExtensions requiredFeatures requiredFonts requiredFormats schemaLocation
    snapshotTime specularConstant specularExponent spreadMethod startOffset stdDeviation stitchTiles
    surfaceScale syncBehavior syncBehaviorDefault syncMaster syncTolerance syncToleranceDefault
    systemLanguage tableValues targetX targetY textLength timelineBegin transformBehavior viewBox
    xChannelSelector yChannelSelector zoomAndPan""".split()
)
MIXED_CASE_FOREIGN_ELEMENT_NAMES = frozenset(
    """animateColor animateMotion animateTransform clipPath feBlend feColorMatrix feComponentTransfer
    feComposite feConvolveMatrix feDiffuseLighting feDisplacementMap feDistantLight feDropShadow
    feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur feImage feMerge feMergeNode feMorphology
    feOffset fePointLight feSpecularLighting feSpotLight feTile feTurbulence foreignObject
    linearGradient radialGradient solidColor textArea textPath""".split()
)


def canonical_element_name(element_name: str) -> str:
    if ":" in element_name or element_name in MIXED_CASE_FOREIGN_ELEMENT_NAMES:
        return element_name
    return strings.to_lower(element_name)


def canonical_attribute_name(attrib_name: str) -> str:
    if ":" in attrib_name or attrib_name in MIXED_CASE_FOREIGN_ATTRIBUTE_NAMES:
        return attrib_name
    return strings.to_lower(attrib_name)


def canonical_keyword_attribute_value(keyword_value: str) -> str:
    return strings.to_lower(keyword_value)


def _is_ident_start(ch: str) -> bool:
    return "A" <= ch <= "Z" or "a" <= ch <= "z"


def _is_valueless_attribute(attrib_name: str) -> bool:
    return canonical_attribute_name(attrib_name) in VALUELESS_ATTRIB_NAMES


class _AbstractTokenStream:
    def __init__(self) -> None:
        self._tok: HtmlToken | None = None

    def has_next(self) -> bool:
        if self._tok is None:
            self._tok = self.produce()
        return self._tok is not None

    def next(self) -> HtmlToken:
        if self._tok is None:
            self._tok = self.produce()
        token = self._tok
        if token is None:
            raise StopIteration
        self._tok = None
        return token

    def produce(self) -> HtmlToken | None:
        raise NotImplementedError


_TAGNAME, _SLASH, _BANG, _BANG_DASH, _COMMENT, _COMMENT_DASH, _COMMENT_DASH_DASH = range(7)
_DIRECTIVE, _DONE, _BOGUS_COMMENT, _SERVER_CODE, _SERVER_CODE_PCT = range(7, 12)


class HtmlInputSplitter(_AbstractTokenStream):
    def __init__(self, input: str):
        super().__init__()
        self.input = input
        self.offset = 0
        self.in_tag = False
        self.in_escape_exempt_block = False
        self.escape_exempt_tag_name: str | None = None
        self.text_escaping_mode: html_text_escaping_mode.HtmlTextEscapingMode | None = None
        self.last_non_ignorable: HtmlToken | None = None

    def produce(self) -> HtmlToken | None:
        token = self.parse_token()
        if token is None:
            return None
        if self.in_escape_exempt_block:
            # the content of script, style, textarea, ... is not markup until its end tag
            if token.type != HtmlTokenType.SERVERCODE:
                literal = (
                    HtmlTokenType.TEXT
                    if self.text_escaping_mode == html_text_escaping_mode.HtmlTextEscapingMode.RCDATA
                    else HtmlTokenType.UNESCAPED
                )
                token = _reclassify(token, literal)
        elif token.type == HtmlTokenType.TAGBEGIN:
            canon_tag_name = canonical_element_name(self.input[token.start + 1 : token.end])
            if html_text_escaping_mode.is_tag_followed_by_literal_content(canon_tag_name):
                self.escape_exempt_tag_name = canon_tag_name
                self.text_escaping_mode = html_text_escaping_mode.get_mode_for_tag(canon_tag_name)
        elif token.type == HtmlTokenType.TAGEND:
            self.in_escape_exempt_block = self.escape_exempt_tag_name is not None
        return token

    def _canonical_element_name(self, start: int, end: int) -> str:
        return canonical_element_name(self.input[start:end])

    def parse_token(self) -> HtmlToken | None:
        input = self.input
        start = self.offset
        limit = len(input)
        if start == limit:
            return None
        end = start + 1
        type: HtmlTokenType | None = None
        ch = input[start]
        if self.in_tag:
            if ch == ">":
                type = HtmlTokenType.TAGEND
                self.in_tag = False
            elif ch == "/":
                if end != limit and input[end] == ">":
                    type = HtmlTokenType.TAGEND
                    self.in_tag = False
                    end += 1
                else:
                    type = HtmlTokenType.TEXT
            elif ch == "=":
                type = HtmlTokenType.TEXT
            elif ch == '"' or ch == "'":
                type = HtmlTokenType.QSTRING
                while end < limit:
                    if input[end] == ch:
                        end += 1
                        break
                    end += 1
            elif not is_whitespace(ch):
                type = HtmlTokenType.TEXT
                while end < limit:
                    ch = input[end]
                    last = self.last_non_ignorable
                    if (
                        (last is None or not last.token_in_context_matches(input, "="))
                        and ch == "/"
                        and end + 1 < limit
                        and input[end + 1] == ">"
                    ):
                        break
                    if ch == ">" or ch == "=" or is_whitespace(ch):
                        break
                    if (ch == '"' or ch == "'") and end + 1 < limit:
                        ch2 = input[end + 1]
                        if is_whitespace(ch2) or ch2 == ">" or ch2 == "/":
                            end += 1
                            break
                    end += 1
            else:
                type = HtmlTokenType.IGNORABLE
                while end < limit and is_whitespace(input[end]):
                    end += 1
        elif ch == "<":
            if end == limit:
                type = HtmlTokenType.TEXT
            else:
                ch = input[end]
                state = None
                if ch == "/":  # a close tag?
                    state = _SLASH
                    end += 1
                elif ch == "!":  # a comment or a declaration
                    if not self.in_escape_exempt_block:
                        state = _BANG
                    end += 1
                elif ch == "?":
                    if not self.in_escape_exempt_block:
                        state = _BOGUS_COMMENT
                    end += 1
                elif ch == "%":
                    state = _SERVER_CODE
                    end += 1
                elif _is_ident_start(ch) and not self.in_escape_exempt_block:
                    state = _TAGNAME
                    end += 1
                elif ch == "<":
                    type = HtmlTokenType.TEXT
                else:
                    end += 1
                if state is not None:
                    done = False
                    while end < limit:
                        ch = input[end]
                        if state == _TAGNAME:
                            if is_whitespace(ch) or ch in ">/<":
                                if (
                                    self.in_escape_exempt_block
                                    and input[start + 1] == "/"
                                    and self.text_escaping_mode
                                    != html_text_escaping_mode.HtmlTextEscapingMode.PLAIN_TEXT
                                    and self._canonical_element_name(start + 2, end)
                                    == self.escape_exempt_tag_name
                                ):
                                    self.in_escape_exempt_block = False
                                    self.escape_exempt_tag_name = None
                                    self.text_escaping_mode = None
                                type = HtmlTokenType.TAGBEGIN
                                self.in_tag = not self.in_escape_exempt_block
                                done = True  # breaks before the step: the delimiter belongs to the next token
                                break
                        elif state == _SLASH:
                            if is_letter(ch):
                                state = _TAGNAME
                            else:
                                if ch == "<":
                                    type = HtmlTokenType.TEXT
                                else:
                                    end += 1
                                done = True
                                break
                        elif state == _BANG:
                            state = _BANG_DASH if ch == "-" else _DIRECTIVE
                        elif state == _BANG_DASH:
                            state = _COMMENT if ch == "-" else _DIRECTIVE
                        elif state == _COMMENT:
                            if ch == "-":
                                state = _COMMENT_DASH
                        elif state == _COMMENT_DASH:
                            state = _COMMENT_DASH_DASH if ch == "-" else _COMMENT_DASH
                        elif state == _COMMENT_DASH_DASH:
                            if ch == ">":
                                type = HtmlTokenType.COMMENT
                                state = _DONE
                            elif ch == "-":
                                state = _COMMENT_DASH_DASH
                            else:
                                state = _COMMENT_DASH
                        elif state == _DIRECTIVE:
                            if ch == ">":
                                type = HtmlTokenType.DIRECTIVE
                                state = _DONE
                        elif state == _BOGUS_COMMENT:
                            if ch == ">":
                                type = HtmlTokenType.QMARKMETA
                                state = _DONE
                        elif state == _SERVER_CODE:
                            if ch == "%":
                                state = _SERVER_CODE_PCT
                        elif state == _SERVER_CODE_PCT:
                            if ch == ">":
                                type = HtmlTokenType.SERVERCODE
                                state = _DONE
                            elif ch != "%":
                                state = _SERVER_CODE
                        end += 1
                        if state == _DONE:
                            done = True
                            break
                    if not done and end == limit:
                        # cut off in the middle: what the state had accumulated so far
                        if state == _BOGUS_COMMENT:
                            type = HtmlTokenType.QMARKMETA
                        elif state in (_COMMENT, _COMMENT_DASH, _COMMENT_DASH_DASH):
                            type = HtmlTokenType.COMMENT
                        elif state in (_DIRECTIVE, _SERVER_CODE, _SERVER_CODE_PCT):
                            type = HtmlTokenType.SERVERCODE
                        elif state == _TAGNAME:
                            type = HtmlTokenType.TAGBEGIN
                        else:
                            type = HtmlTokenType.TEXT
        if type is None:  # text up to the next "<"
            while end < limit and input[end] != "<":
                end += 1
            type = HtmlTokenType.TEXT
        self.offset = end
        result = HtmlToken(start, end, type)
        if type != HtmlTokenType.IGNORABLE:
            self.last_non_ignorable = result
        return result


_OUTSIDE_TAG, _IN_TAG, _SAW_NAME, _SAW_EQ = range(4)


class HtmlLexer(_AbstractTokenStream):
    def __init__(self, input: str):
        super().__init__()
        self.input = input
        self.splitter = HtmlInputSplitter(input)
        self.state = _OUTSIDE_TAG
        self.lookahead: deque[HtmlToken] = deque()

    def produce(self) -> HtmlToken | None:
        token = self.read_token()
        if token is None:
            return None
        kind = token.type
        if kind == HtmlTokenType.TAGBEGIN:
            self.state = _IN_TAG
        elif kind == HtmlTokenType.TAGEND:
            if self.state == _SAW_EQ:  # an "=" with nothing after it is an empty value
                self.pushback_token(token)
                self.state = _IN_TAG
                return HtmlToken(token.start, token.start, HtmlTokenType.ATTRVALUE)
            self.state = _OUTSIDE_TAG
        elif kind == HtmlTokenType.IGNORABLE:
            return self.produce()
        elif self.state == _OUTSIDE_TAG:
            if kind in (HtmlTokenType.TEXT, HtmlTokenType.UNESCAPED):
                token = self.collapse_subsequent(token)
        elif self.state == _IN_TAG:
            if kind == HtmlTokenType.TEXT and not token.token_in_context_matches(self.input, "="):
                token = _reclassify(token, HtmlTokenType.ATTRNAME)
                self.state = _SAW_NAME
        elif self.state == _SAW_NAME:
            if kind == HtmlTokenType.TEXT:
                if token.token_in_context_matches(self.input, "="):
                    self.state = _SAW_EQ
                    return self.produce()
                token = _reclassify(token, HtmlTokenType.ATTRNAME)
            else:
                self.state = _IN_TAG
        elif self.state == _SAW_EQ:
            if kind in (HtmlTokenType.TEXT, HtmlTokenType.QSTRING):
                if kind == HtmlTokenType.TEXT:
                    token = self.collapse_attribute_name(token)
                token = _reclassify(token, HtmlTokenType.ATTRVALUE)
                self.state = _IN_TAG
        return token

    def collapse_subsequent(self, token: HtmlToken) -> HtmlToken:
        """Neighbouring tokens of the same type are one."""
        collapsed = token
        while (next_ := self.peek_token(0)) is not None and next_.type == token.type:
            self.read_token()
            collapsed = HtmlToken(collapsed.start, next_.end, token.type)
        return collapsed

    def collapse_attribute_name(self, token: HtmlToken) -> HtmlToken:
        """A value that is several words ("red green") up to the "=" or the tag's end is one value."""
        input = self.input
        n_to_merge = 0
        while (t := self.peek_token(n_to_merge)) is not None:
            if t.type == HtmlTokenType.IGNORABLE:
                tok = self.peek_token(n_to_merge + 1)
                if tok is None or tok.type != HtmlTokenType.TEXT:
                    break
                if _is_valueless_attribute(input[tok.start : tok.end]):
                    break
                eq = self.peek_token(n_to_merge + 2)
                if eq is not None and eq.type == HtmlTokenType.IGNORABLE:
                    eq = self.peek_token(n_to_merge + 3)
                if eq is None or eq.token_in_context_matches(input, "="):
                    break
            elif t.type != HtmlTokenType.TEXT:
                break
            n_to_merge += 1
        if n_to_merge == 0:
            return token
        end = token.end
        while True:
            end = self.read_token().end
            n_to_merge -= 1
            if n_to_merge <= 0:
                break
        return HtmlToken(token.start, end, HtmlTokenType.TEXT)

    def read_token(self) -> HtmlToken | None:
        if self.lookahead:
            return self.lookahead.popleft()
        return self.splitter.next() if self.splitter.has_next() else None

    def peek_token(self, i: int) -> HtmlToken | None:
        while len(self.lookahead) <= i and self.splitter.has_next():
            self.lookahead.append(self.splitter.next())
        return self.lookahead[i] if len(self.lookahead) > i else None

    def pushback_token(self, token: HtmlToken) -> None:
        self.lookahead.appendleft(token)
