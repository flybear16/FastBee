"""org.owasp.html.CssGrammar: a style attribute read as declarations, each value as a stream of
tokens handed to a ``PropertyHandler`` (the styling policy)."""

from __future__ import annotations

from fastbee.owasp import css_tokens
from fastbee.owasp._java import MAX_CODE_POINT, append_code_point
from fastbee.owasp.strings import to_lower
from fastbee.web.errors import JavaError

T = css_tokens.TokenType
_OPENING = (T.LEFT_CURLY, T.LEFT_PAREN, T.LEFT_SQUARE)
_CLOSING = (T.RIGHT_CURLY, T.RIGHT_PAREN, T.RIGHT_SQUARE)
_SKIPPED = (T.AT, T.BAD_DIMENSION, T.COLUMN, T.DOT_IDENT, T.HASH_ID, T.MATCH, T.UNICODE_RANGE, T.WHITESPACE)
_PUNCTUATION = (
    T.LEFT_CURLY,
    T.LEFT_PAREN,
    T.LEFT_SQUARE,
    T.RIGHT_CURLY,
    T.RIGHT_PAREN,
    T.RIGHT_SQUARE,
    T.COMMA,
    T.COLON,
    T.DELIM,
)


class PropertyHandler:
    def start_property(self, property_name: str) -> None:
        raise NotImplementedError

    def quantity(self, token: str) -> None:
        raise NotImplementedError

    def identifier(self, token: str) -> None:
        raise NotImplementedError

    def hash(self, token: str) -> None:
        raise NotImplementedError

    def quoted_string(self, token: str) -> None:
        raise NotImplementedError

    def url(self, token: str) -> None:
        raise NotImplementedError

    def punctuation(self, token: str) -> None:
        raise NotImplementedError

    def start_function(self, token: str) -> None:
        raise NotImplementedError

    def end_function(self, token: str) -> None:
        raise NotImplementedError

    def end_property(self) -> None:
        raise NotImplementedError


def _error_recovery_until_semi_or_close_bracket(it: css_tokens.TokenIterator) -> None:
    bracket_depth = 0
    while it.has_next():
        type = it.type()
        if type == T.SEMICOLON:
            it.advance()
            return
        if type in _OPENING:
            bracket_depth += 1
        elif type in _CLOSING:
            bracket_depth -= 1
            if bracket_depth <= 0:
                if bracket_depth != 0:
                    it.advance()
                return
        it.advance()


def parse_property_group(css: str, handler: PropertyHandler) -> None:
    it = css_tokens.CssTokens.lex(css).start()
    while it.has_token_after_space():
        if it.type() != T.IDENT:
            _error_recovery_until_semi_or_close_bracket(it)
            continue
        name = it.next()
        if not (it.has_token_after_space() and it.token() == ":"):
            _error_recovery_until_semi_or_close_bracket(it)
            continue
        it.advance()
        handler.start_property(to_lower(name))
        _parse_property_value(it, handler)
        handler.end_property()


def _parse_property_value(it: css_tokens.TokenIterator | None, handler: PropertyHandler) -> None:
    while it.has_next():  # a None is Java's NullPointerException on an unpaired bracket
        type = it.type()
        token = it.token()
        if type == T.SEMICOLON:
            it.advance()
            break
        if type == T.FUNCTION:
            actuals = it.splice_to_end()
            if actuals is None:
                raise JavaError(None, "java.lang.NullPointerException")
            handler.start_function(token)
            _parse_property_value(actuals, handler)
            handler.end_function(token)
            continue  # the cursor is already past the token
        if type == T.IDENT:
            handler.identifier(token)
        elif type == T.HASH_UNRESTRICTED:
            if len(token) == 4 or len(token) == 7:
                handler.hash(token)
        elif type == T.STRING:
            handler.quoted_string(token)
        elif type == T.URL:
            handler.url(token)
        elif type in (T.DIMENSION, T.NUMBER, T.PERCENTAGE):
            handler.quantity(token)
        elif type in _PUNCTUATION:
            handler.punctuation(token)
        # AT, BAD_DIMENSION, COLUMN, DOT_IDENT, HASH_ID, MATCH, UNICODE_RANGE, WHITESPACE: nothing
        it.advance()


def css_content(token: str) -> str:
    """The content of a string or url token: without its quotes, its escapes decoded."""
    n = len(token)
    pos = 0
    sb: list[str] | None = None
    if n >= 2:
        ch0 = token[0]
        if (ch0 == '"' or ch0 == "'") and ch0 == token[n - 1]:
            pos = 1
            n -= 1
            sb = []
    while True:
        esc = token.find("\\", pos) if pos <= n else -1
        if esc < 0:
            break
        end = esc + 2
        if esc > n:
            break
        if sb is None:
            sb = []
        sb += token[pos:esc]
        codepoint = ord(token[end - 1])
        if _is_hex(codepoint):
            while end < n and _is_hex(ord(token[end])):
                end += 1
            try:
                codepoint = int(token[esc + 1 : end], 16)
            except ValueError:
                codepoint = 0xFFFD  # unknown code point
            if end < n and token[end] in " \t":  # an ignorable follower of a hex escape
                end += 1
        if codepoint > MAX_CODE_POINT:
            raise JavaError(None, "java.lang.IllegalArgumentException")  # appendCodePoint's
        append_code_point(sb, codepoint)
        pos = end
    if sb is None:
        return token
    return "".join(sb) + token[pos:n]


def _is_hex(codepoint: int) -> bool:
    return 48 <= codepoint <= 57 or 65 <= codepoint <= 70 or 97 <= codepoint <= 102
