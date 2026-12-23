"""org.owasp.html.CssTokens: the CSS tokenizer.

``lex`` writes a normalized copy of the style text (escapes decoded, numbers written without
their excess zeros, units lower-cased) and, over that copy, the breaks between tokens with their
types, and which bracket pairs with which.  A ``TokenIterator`` walks them.
"""

from __future__ import annotations

from enum import Enum
from typing import NamedTuple

from fastbee.owasp._java import append_code_point


class TokenType(Enum):
    IDENT = 1
    DOT_IDENT = 2
    FUNCTION = 3
    AT = 4
    HASH_ID = 5
    HASH_UNRESTRICTED = 6
    STRING = 7
    URL = 8
    DELIM = 9
    NUMBER = 10
    PERCENTAGE = 11
    DIMENSION = 12
    BAD_DIMENSION = 13
    UNICODE_RANGE = 14
    MATCH = 15
    COLUMN = 16
    WHITESPACE = 17
    COLON = 18
    SEMICOLON = 19
    COMMA = 20
    LEFT_SQUARE = 21
    RIGHT_SQUARE = 22
    LEFT_PAREN = 23
    RIGHT_PAREN = 24
    LEFT_CURLY = 25
    RIGHT_CURLY = 26


T = TokenType
_BRACKETS = {"(": (")", T.LEFT_PAREN), "[": ("]", T.LEFT_SQUARE), "{": ("}", T.LEFT_CURLY)}
_DELIM_SPACED = frozenset("~|^$\\.+-@/<")
_IDENT_PART_ASCII = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-")
_LINE_TERMINATORS = frozenset("\n\r\f")
_UNIT_TYPES = {
    **dict.fromkeys("em ex ch rem vh vw vmin vmax px mm cm in pt pc".split(), 0),  # LENGTH_UNIT_TYPE
    **dict.fromkeys("deg rad grad turn".split(), 1),  # ANGLE_UNIT_TYPE
    "s": 2,
    "ms": 2,  # TIME_UNIT_TYPE
    "hz": 3,
    "khz": 3,  # FREQUENCY_UNIT_TYPE
    **dict.fromkeys("dpi dpcm dppx".split(), 4),  # RESOLUTION_UNIT_TYPE
}
_URL_SAFE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~:/?#[]@!$&+,;=%")
_HEX = "0123456789abcdef"
_HEX_ENCODED_BITMASK = (
    (1 << 0) | (1 << 10) | (1 << 13) | (1 << 12) | (1 << 34) | (1 << 39) | (1 << 38) | (1 << 60) | (1 << 62)
)


def is_line_terminator(ch: str) -> bool:
    return ch in _LINE_TERMINATORS


def _is_hex(codepoint: int) -> bool:
    return 48 <= codepoint <= 57 or 65 <= codepoint <= 70 or 97 <= codepoint <= 102


def _is_decimal(ch: str) -> bool:
    return "0" <= ch <= "9"


def _is_defined(codepoint: int) -> bool:
    """Character.isDefined: assigned in Unicode, and a code point at all."""
    import unicodedata

    return codepoint <= 0x10FFFF and unicodedata.category(chr(codepoint)) != "Cn"


def _is_ident_part(codepoint: int) -> bool:
    if codepoint >= 0x80:
        return _is_defined(codepoint) and codepoint != 0xFEFF
    return codepoint >= 0 and chr(codepoint) in _IDENT_PART_ASCII


def _is_hex_encoded(codepoint: int) -> bool:
    return 0 <= codepoint < 63 and 0 != ((1 << codepoint) & _HEX_ENCODED_BITMASK)


class Brackets(NamedTuple):
    """The brackets of the token list, flat: an open bracket's token index with the index of its
    close, and each close with its open."""

    brackets: list[int]

    def partner(self, token_index: int) -> int:
        bracket_index = self.bracket_index_for_token(token_index)
        if bracket_index < 0:
            return -1
        return self.brackets[(bracket_index << 1) + 1]

    def bracket_index_for_token(self, target: int) -> int:
        left, right = 0, len(self.brackets) >> 1
        while left < right:
            mid = left + ((right - left) >> 1)
            value = self.brackets[mid << 1]
            if value == target:
                return mid
            if value < target:
                left = mid + 1
            else:
                right = mid
        return -1


class CssTokens(NamedTuple):
    normalized_css: str
    brackets: Brackets
    token_breaks: list[int]  # the start of every token, then the end of the last
    token_types: list[TokenType]

    def start(self) -> TokenIterator:
        return TokenIterator(self, len(self.token_types))

    def __iter__(self):
        return self.start()

    @staticmethod
    def lex(css: str) -> CssTokens:
        return _Lexer(css).run()


EMPTY = CssTokens("", Brackets([]), [], [])


class TokenIterator:
    def __init__(self, tokens: CssTokens, limit: int):
        self.tokens = tokens
        self.token_index = 0
        self.limit = limit

    def has_next(self) -> bool:
        return self.has_token()

    def next(self) -> str:
        if not self.has_token():
            raise StopIteration
        token = self.token()
        self.advance()
        return token

    def __iter__(self):
        return self

    def __next__(self) -> str:
        if not self.has_token():
            raise StopIteration
        token = self.token()
        self.advance()
        return token

    def splice_to_end(self) -> TokenIterator | None:
        """The tokens up to the bracket that closes the one at the cursor; the cursor then sits
        after it.  None when the cursor is not on a bracket the table knows."""
        if not self.has_next():
            raise StopIteration
        end = self.tokens.brackets.partner(self.token_index)
        if end < 0:
            return None
        between = TokenIterator(self.tokens, end)
        between.token_index = self.token_index + 1
        self.token_index = end + 1
        return between

    def token(self) -> str:
        return self.tokens.normalized_css[self.start_offset() : self.end_offset()]

    def has_token(self) -> bool:
        return self.token_index < self.limit

    def has_token_after_space(self) -> bool:
        while self.has_token():
            if self.type() != T.WHITESPACE:
                return True
            self.advance()
        return False

    def type(self) -> TokenType:
        return self.tokens.token_types[self.token_index]

    def seek(self, new_token_index: int) -> None:
        self.token_index = new_token_index

    def advance(self) -> None:
        if not self.has_token():
            raise StopIteration
        self.token_index += 1

    def backup(self) -> None:
        if self.token_index == 0:
            raise StopIteration
        self.token_index -= 1

    def start_offset(self) -> int:
        return self.tokens.token_breaks[self.token_index]

    def end_offset(self) -> int:
        return self.tokens.token_breaks[self.token_index + 1]


class _Lexer:
    def __init__(self, css: str):
        self.css = css
        self.sb: list[str] = []  # the normalized copy as it is written
        self.pos = 0
        self.css_limit = len(css)
        self.token_types: list[TokenType] | None = None
        self.token_breaks: list[int] = []
        self.brackets: list[int] = []
        self.open: list[tuple[int, str]] = []  # (the bracket's index in `brackets`, its close)

    def run(self) -> CssTokens:
        self.lex()
        return self.build()

    # ------------------------------------------------------------ brackets

    def open_bracket(self, bracket_char: str) -> TokenType:
        close, type = _BRACKETS[bracket_char]
        self.open.append((len(self.brackets), close))
        self.brackets += [len(self.token_breaks), -1]
        self.sb.append(bracket_char)
        return type

    def close_bracket(self, bracket_char: str) -> None:
        n = len(self.open)
        while True:
            if n == 0:  # a close without an open: what came before is its own token
                self.break_output()
                return
            n -= 1
            if bracket_char == self.open[n][1]:
                break
        self.close_brackets(n)

    def close_brackets(self, open_after_close: int) -> None:
        """Close the open brackets above ``open_after_close``, innermost first; each is a token."""
        close_token_index = len(self.token_breaks)
        while len(self.open) > open_after_close:
            open_bracket_index, close_bracket = self.open.pop()
            open_token_index = self.brackets[open_bracket_index]
            self.brackets[open_bracket_index + 1] = close_token_index
            self.brackets += [close_token_index, open_token_index]
            self.sb.append(close_bracket)
            close_token_index += 1

    # ------------------------------------------------------------ the result

    def build(self) -> CssTokens:
        start_of_close_brackets = len(self.sb)
        self.close_brackets(0)
        self.emit_merged_tokens(start_of_close_brackets, len(self.sb))
        if self.token_types is None:
            return EMPTY
        css_end = len(self.sb)
        if css_end > 0 and self.sb[css_end - 1] == " ":  # the separator the last token wrote
            css_end -= 1
            self.token_types.pop()
            self.token_breaks.pop()
        normalized_css = "".join(self.sb[:css_end])
        self.token_breaks.append(len(normalized_css))
        return CssTokens(normalized_css, Brackets(self.brackets), self.token_breaks, self.token_types)

    def emit_merged_tokens(self, start: int, end: int) -> None:
        """Each character written between ``start`` and ``end`` is a token of its own."""
        kinds = {" ": T.WHITESPACE, "}": T.RIGHT_CURLY, ")": T.RIGHT_PAREN, "]": T.RIGHT_SQUARE}
        for e in range(start, end):
            self.emit_token(kinds.get(self.sb[e], T.DELIM), e)

    def emit_token(self, type: TokenType, start_of_output_token: int) -> None:
        if not self.token_breaks or self.token_breaks[-1] != start_of_output_token:
            self.token_breaks.append(start_of_output_token)
            self.token_types.append(type)

    # ------------------------------------------------------------ the loop

    def lex(self) -> None:
        self.consume_ignorable()
        self.sb.clear()
        if self.pos == self.css_limit:
            return
        self.token_types = []
        css, css_limit = self.css, self.css_limit
        while self.pos < css_limit:
            ch = css[self.pos]
            start_of_token = self.pos
            start_of_output_token = len(self.sb)
            type: TokenType | None = None
            if ch in "\t\n\f\r \ufeff":
                self.consume_ignorable()
                type = T.WHITESPACE
            elif ch == "/":
                lookahead = css[self.pos + 1] if self.pos + 1 < css_limit else "\0"
                if lookahead in "/*":  # a comment
                    self.consume_ignorable()
                    type = T.WHITESPACE
                else:
                    self.consume_delim(ch)
                    type = T.DELIM
            elif ch == "<":
                if self.consume_ignorable():  # <!--
                    type = T.WHITESPACE
                else:
                    self.consume_delim("<")
                    type = T.DELIM
            elif ch == ">":
                self.break_output()
                self.sb.append(">")
                type = T.DELIM
                self.pos += 1
            elif ch == "@":
                if self.consume_at_keyword():
                    type = T.AT
                else:
                    self.consume_delim(ch)
                    type = T.DELIM
            elif ch == "#":
                self.sb.append("#")
                hash_type = self.consume_hash()
                if hash_type is not None:
                    type = hash_type
                else:
                    self.pos += 1
                    self.sb.append(" ")
                    type = T.DELIM
            elif ch == '"' or ch == "'":
                type = self.consume_string()
            elif ch in "Uu":
                if self.consume_unicode_range():
                    type = T.UNICODE_RANGE
                else:
                    type = self.consume_ident_or_url_or_function()
            elif "0" <= ch <= "9":
                type = self.consume_number_or_percentage_or_dimension()
            elif ch in "+-.":
                lookahead = css[self.pos + 1] if self.pos + 1 < css_limit else "\0"
                if _is_decimal(lookahead) or (
                    lookahead == "." and self.pos + 2 < css_limit and _is_decimal(css[self.pos + 2])
                ):
                    type = self.consume_number_or_percentage_or_dimension()
                elif ch == "+":
                    self.consume_delim(ch)
                    type = T.DELIM
                elif ch == "-":
                    if self.consume_ignorable():  # -->
                        type = T.WHITESPACE
                    else:
                        ident_type = self.consume_ident_or_url_or_function()
                        if ident_type is None:
                            self.break_output()
                            self.consume_delim(ch)
                            type = T.DELIM
                        else:
                            type = ident_type
                elif _is_ident_part(ord(lookahead)):
                    self.sb.append(".")
                    self.pos += 1
                    self.consume_ident(False)
                    if self.pos != start_of_token + 1:
                        type = T.DOT_IDENT
                        if self.pos < css_limit and css[self.pos] == "(":
                            self.sb.append(" ")
                    else:
                        type = T.DELIM
                        self.sb.append(" ")
                else:
                    self.consume_delim(".")
                    type = T.DELIM
            elif ch == ":":
                self.consume_delim(ch)
                type = T.COLON
            elif ch == ";":
                self.consume_delim(ch)
                type = T.SEMICOLON
            elif ch == ",":
                self.consume_delim(ch)
                type = T.COMMA
            elif ch in "[({":
                type = self.open_bracket(ch)
                self.pos += 1
            elif ch in ")}]":
                self.close_bracket(ch)
                self.pos += 1
                type = T.DELIM
            elif ch in "~|^$*":
                lookahead = css[self.pos + 1] if self.pos + 1 < css_limit else "\0"
                if lookahead == "=":
                    self.consume_match(ch)
                    type = T.MATCH
                elif ch == "|" and lookahead == "|":
                    self.consume_column()
                    type = T.COLUMN
                else:
                    self.consume_delim(ch)
                    type = T.DELIM
            elif ch == "_" or ch == "\\":
                ident_type = self.consume_ident_or_url_or_function()
                if ident_type is not None:
                    type = ident_type
                else:
                    self.pos += 1  # drop
                    self.break_output()
                    type = T.WHITESPACE
            else:
                ch_lower = chr(ord(ch) | 32)
                if "a" <= ch_lower <= "z" or ord(ch) >= 0x80:
                    ident_type = self.consume_ident_or_url_or_function()
                    if ident_type is not None:
                        type = ident_type
                    else:  # an undefined code point
                        self.pos += 1
                        self.break_output()
                        type = T.WHITESPACE
                elif ord(ch) > 0x20:
                    self.consume_delim(ch)
                    type = T.DELIM
                else:  # ignore
                    self.consume_ignorable()
                    type = T.WHITESPACE
            if type is None and self.pos == start_of_token:
                type = T.WHITESPACE
                self.break_output()
                self.pos += 1
            end_of_output_token = len(self.sb)
            if end_of_output_token > start_of_output_token:
                if type == T.DELIM:
                    self.emit_merged_tokens(start_of_output_token, end_of_output_token)
                else:
                    if type != T.WHITESPACE and self.sb[start_of_output_token] == " ":
                        self.emit_token(T.WHITESPACE, start_of_output_token)
                        start_of_output_token += 1
                    self.emit_token(type, start_of_output_token)
                    if type != T.WHITESPACE:
                        sb_len = len(self.sb)
                        if start_of_output_token + 1 < sb_len and self.sb[sb_len - 1] == " ":
                            self.emit_token(T.WHITESPACE, sb_len - 1)

    # ------------------------------------------------------------ pieces

    def consume_delim(self, ch: str) -> None:
        self.sb.append(ch)
        if ch in _DELIM_SPACED:
            self.sb.append(" ")
        self.pos += 1

    def consume_ignorable(self) -> bool:
        """Whitespace, comments and the CDO/CDC markers; whether anything was skipped."""
        css, css_limit = self.css, self.css_limit
        pos_before = self.pos
        while self.pos < css_limit:
            pos = self.pos
            ch = css[pos]
            if ord(ch) <= 0x20 or ch == "\ufeff":
                self.pos += 1
            elif pos + 1 == css_limit:
                break
            elif ch == "/":
                next_ = css[pos + 1]
                if next_ == "*":
                    self.pos += 2
                    while self.pos < css_limit:
                        ast = css.find("*", self.pos)
                        if ast < 0:
                            self.pos = css_limit  # an unclosed /* comment
                            break
                        self.pos = ast + 1
                        while self.pos < css_limit and css[self.pos] == "*":
                            self.pos += 1
                        if self.pos < css_limit and css[self.pos] == "/":
                            self.pos += 1
                            break
                elif next_ == "/":  # non-standard but widely supported
                    while True:
                        self.pos += 1
                        if self.pos >= css_limit or is_line_terminator(css[self.pos]):
                            break
                else:
                    break
            elif ch == "<":
                if pos + 3 < css_limit and css[pos + 1 : pos + 4] == "!--":
                    self.pos += 4
                else:
                    break
            elif ch == "-":
                if pos + 2 < css_limit and css[pos + 1 : pos + 3] == "->":
                    self.pos += 3
                else:
                    break
            else:
                break
        if self.pos == pos_before:
            return False
        self.break_output()
        return True

    def break_output(self) -> None:
        if self.sb and self.sb[-1] != " ":
            self.sb.append(" ")

    def consume_column(self) -> None:
        self.pos += 2
        self.sb += "||"

    def consume_match(self, ch: str) -> None:
        self.pos += 2
        self.sb += [ch, "="]

    def consume_ident(self, allow_first_digit: bool) -> None:
        css_limit = self.css_limit
        last = -1
        n_codepoints = 0
        sb_at_start = len(self.sb)
        pos_at_start = self.pos
        while self.pos < css_limit:
            pos_before = self.pos
            decoded = self.read_codepoint()
            if decoded == 92:  # "\"
                decoded = self.consume_and_decode_escape_sequence()
            else:
                self.pos += 1
            if decoded >= 0 and _is_ident_part(decoded):
                if not allow_first_digit and n_codepoints < 2 and 48 <= decoded <= 57:
                    if last == 45 or last == -1:  # a digit may not start a name, nor follow "-"
                        self.pos = pos_at_start
                        del self.sb[sb_at_start:]
                        return
                append_code_point(self.sb, decoded)
                last = decoded
                n_codepoints += 1
            else:
                self.pos = pos_before
                return

    def consume_at_keyword(self) -> bool:
        buffer_length_before_write = len(self.sb)
        self.sb.append("@")
        self.pos += 1
        pos_before_keyword = self.pos
        self.consume_ident(False)
        if self.pos == pos_before_keyword:
            self.pos -= 1  # back up over "@"
            del self.sb[buffer_length_before_write:]
            return False
        return True

    def consume_and_decode_escape_sequence(self) -> int:
        """A backslash escape: a hex code point (and one whitespace after it) or the next
        character itself; -1 at the end of the text or before a line break."""
        css, css_limit = self.css, self.css_limit
        if self.pos + 1 >= css_limit:
            return -1
        esc = css[self.pos + 1]
        if is_line_terminator(esc):
            return -1
        esc_lower = chr(ord(esc) | 32)
        if _is_decimal(esc) or "a" <= esc_lower <= "f":
            hex_value = 0
            hex_start = self.pos + 1
            hex_limit = min(self.pos + 7, css_limit)
            hex_end = hex_start
            while True:
                hex_value = (hex_value << 4) | (ord(esc) - 48 if esc <= "9" else ord(esc_lower) - 87)
                hex_end += 1
                if hex_end == hex_limit:
                    break
                esc = css[hex_end]
                esc_lower = chr(ord(esc) | 32)
                if not (_is_decimal(esc) or "a" <= esc_lower <= "f"):
                    break
            if not _is_defined(hex_value):
                hex_value = 0xFFFD
            self.pos = hex_end
            if self.pos < css_limit:
                next_ = css[self.pos]
                if next_ == " " or next_ == "\t" or is_line_terminator(next_):
                    self.pos += 1
            return hex_value
        self.pos += 2
        return ord(esc)

    def encode_char_onto_output(self, codepoint: int, last: int) -> None:
        """A string's character as the normalized text writes it."""
        sb = self.sb
        escaped = {
            92: "\\\\",
            0: "\\0",
            10: "\\a",
            12: "\\c",
            13: "\\d",
            34: "\\22",
            38: "\\26",
            39: "\\27",
            60: "\\3c",
            62: "\\3e",
        }
        if codepoint in escaped:
            sb.extend(escaped[codepoint])
            return
        if codepoint == 45:  # "-"
            sb.append("-")
            return
        if _is_hex_encoded(last) and (
            codepoint == 32 or codepoint == 9 or 48 <= codepoint <= 57 or 97 <= (codepoint | 32) <= 102
        ):
            sb.append(" ")
        append_code_point(sb, codepoint)

    def consume_number_or_percentage_or_dimension(self) -> TokenType:
        css, css_limit = self.css, self.css_limit
        is_zero = True
        int_start = self.pos
        if int_start < css_limit and css[int_start] in "-+":
            int_start += 1
        int_end = int_start
        while int_end < css_limit:
            ch = css[int_end]
            if not _is_decimal(ch):
                break
            if ch != "0":
                is_zero = False
            int_end += 1
        fraction_start = int_end
        fraction_end = fraction_start
        if fraction_end < css_limit and css[fraction_end] == ".":
            fraction_end += 1
            while fraction_end < css_limit:
                ch = css[fraction_end]
                if not _is_decimal(ch):
                    break
                if ch != "0":
                    is_zero = False
                fraction_end += 1
        exponent_start = fraction_end
        exponent_int_start = exponent_start
        exponent_end = exponent_start
        is_exponent_zero = True
        if exponent_start < css_limit and chr(ord(css[exponent_start]) | 32) == "e":
            exponent_end = exponent_start + 1
            if exponent_end < css_limit and css[exponent_end] in "+-":
                exponent_end += 1
            exponent_int_start = exponent_end
            while exponent_end < css_limit:
                ch = css[exponent_end]
                if not _is_decimal(ch):
                    break
                if ch != "0":
                    is_exponent_zero = False
                exponent_end += 1
            if exponent_end == exponent_int_start:  # an incomplete exponent
                exponent_int_start = exponent_end = exponent_start
                is_exponent_zero = True
        unit_start = exponent_end
        while unit_start < css_limit and (css[unit_start] == " " or is_line_terminator(css[unit_start])):
            unit_start += 1
        if self.sb and _is_ident_part(ord(self.sb[-1])):
            self.sb.append(" ")
        if int_start != self.pos and css[self.pos] == "-" and not is_zero:
            self.sb.append("-")
        if is_zero:
            self.sb.append("0")
        else:
            while int_start < int_end and css[int_start] == "0":
                int_start += 1
            while fraction_end > fraction_start and css[fraction_end - 1] == "0":
                fraction_end -= 1
            if int_start == int_end:
                self.sb.append("0")  # .5 -> 0.5
            else:
                self.sb += css[int_start:int_end]
            if fraction_end > fraction_start + 1:  # 5. -> 5; 5.0 -> 5
                self.sb += css[fraction_start:fraction_end]
            if not is_exponent_zero:
                self.sb.append("e")
                if css[exponent_int_start - 1] == "-":
                    self.sb.append("-")
                while exponent_int_start < exponent_end and css[exponent_int_start] == "0":
                    exponent_int_start += 1
                self.sb += css[exponent_int_start:exponent_end]
        if unit_start < css_limit and css[unit_start] == "%":
            unit_end = unit_start + 1
            type = T.PERCENTAGE
            self.sb.append("%")
        else:
            buffer_before_unit = len(self.sb)
            self.pos = unit_start
            self.consume_ident(False)
            buffer_after_unit = len(self.sb)
            unit = "".join(self.sb[buffer_before_unit:buffer_after_unit])
            known_unit = unit.lower() in _UNIT_TYPES
            if unit_start == exponent_end or known_unit:  # no intervening space
                unit_end = self.pos
                for i in range(buffer_before_unit, buffer_after_unit):
                    if "A" <= self.sb[i] <= "Z":
                        self.sb[i] = chr(ord(self.sb[i]) | 32)
            else:
                unit_end = unit_start = exponent_end
                del self.sb[buffer_before_unit:]
            if unit_start == unit_end:
                type = T.NUMBER
            elif known_unit:
                type = T.DIMENSION
            else:
                type = T.BAD_DIMENSION
        self.pos = unit_end
        if type != T.PERCENTAGE and self.pos < css_limit and css[self.pos] == ".":
            self.sb.append(" ")
        return type

    def consume_string(self) -> TokenType:
        """A quoted string, written single-quoted whatever its quotes were; one that is not closed
        is dropped."""
        css, css_limit = self.css, self.css_limit
        delim = css[self.pos]
        self.pos += 1
        start_of_string_on_output = len(self.sb)
        self.sb.append("'")
        last = -1
        closed = False
        while self.pos < css_limit:
            ch = css[self.pos]
            if ch == delim:
                self.pos += 1
                closed = True
                break
            if is_line_terminator(ch):
                break
            decoded = ord(ch)
            if ch == "\\":
                if self.pos + 1 < css_limit and is_line_terminator(css[self.pos + 1]):
                    if self.pos + 2 < css_limit and css[self.pos + 1] == "\r" and css[self.pos + 2] == "\n":
                        self.pos += 3
                    else:
                        self.pos += 2
                    continue
                decoded = self.consume_and_decode_escape_sequence()
                if decoded < 0:
                    break
            else:
                self.pos += 1
            self.encode_char_onto_output(decoded, last)
            last = decoded
        if closed:
            self.sb.append("'")
            return T.STRING
        del self.sb[start_of_string_on_output:]  # a <bad-string>
        self.break_output()
        return T.WHITESPACE

    def consume_hash(self) -> TokenType | None:
        self.pos += 1
        before_ident = self.pos
        self.consume_ident(True)
        if self.pos == before_ident:
            self.pos = before_ident - 1
            return None
        for i in range(before_ident, self.pos):
            ch_lower = chr(ord(self.css[i]) | 32)
            if not (_is_decimal(ch_lower) or "a" <= ch_lower <= "f"):
                return T.HASH_ID
        return T.HASH_UNRESTRICTED

    def consume_unicode_range(self) -> bool:
        """A ``U+`` range; when it does not parse, the cursor and the output are as before."""
        css, css_limit = self.css, self.css_limit
        start, start_of_output = self.pos, len(self.sb)
        ok = False
        try:
            self.pos += 1
            if self.pos < css_limit and css[self.pos] == "+":
                self.pos += 1
                self.sb += "U+"
                digits = 0
                while self.pos < css_limit and digits < 6:
                    ch_lower = chr(ord(css[self.pos]) | 32)
                    if _is_decimal(ch_lower) or "a" <= ch_lower <= "f":
                        self.sb.append(ch_lower)
                        digits += 1
                        self.pos += 1
                    else:
                        break
                has_qmark = False
                while self.pos < css_limit and digits < 6 and css[self.pos] == "?":
                    has_qmark = True
                    self.sb.append("?")
                    digits += 1
                    self.pos += 1
                ok = digits != 0
                if ok and self.pos < css_limit and css[self.pos] == "-":
                    if has_qmark:
                        self.sb.append(" ")
                    else:
                        self.pos += 1
                        self.sb.append("-")
                        end_digits = 0
                        while self.pos < css_limit and end_digits < 6:
                            ch_lower = chr(ord(css[self.pos]) | 32)
                            if _is_decimal(ch_lower) or "a" <= ch_lower <= "f":
                                end_digits += 1
                                self.pos += 1
                                self.sb.append(ch_lower)
                            else:
                                break
                        if end_digits == 0:
                            self.pos -= 1
                            self.sb.append(" ")
        finally:
            if not ok:
                self.pos = start
                del self.sb[start_of_output:]
        return ok

    def consume_ident_or_url_or_function(self) -> TokenType | None:
        css, css_limit = self.css, self.css_limit
        buffer_start = len(self.sb)
        pos_before = self.pos
        self.consume_ident(False)
        if self.pos == pos_before:
            return None
        paren_after = self.pos < css_limit and css[self.pos] == "("
        if len(self.sb) - buffer_start == 3 and [chr(ord(c) | 32) for c in self.sb[buffer_start:]] == [
            "u",
            "r",
            "l",
        ]:
            if paren_after and self.consume_url_value():
                self.sb[buffer_start] = "u"
                self.sb[buffer_start + 1] = "r"
                self.sb[buffer_start + 2] = "l"
                return T.URL
            del self.sb[buffer_start:]
            self.break_output()
            return T.WHITESPACE
        if paren_after:
            self.open_bracket("(")
            self.pos += 1
            return T.FUNCTION
        if self.pos + 1 < css_limit and css[self.pos] == ".":
            if "0" <= css[self.pos + 1] <= "9":
                self.sb.append(" ")
        return T.IDENT

    def consume_url_value(self) -> bool:
        css, css_limit = self.css, self.css_limit
        if self.pos == css_limit or css[self.pos] != "(":
            return False
        self.pos += 1
        while self.pos < css_limit:
            ch = css[self.pos]
            if ch != " " and not is_line_terminator(ch):
                break
            self.pos += 1
        if self.pos >= css_limit:
            return False
        ch = css[self.pos]
        if ch == '"' or ch == "'":
            delim = ord(ch)
            self.pos += 1
        else:
            delim = 0
        self.sb += "('"
        while self.pos < css_limit:
            decoded = self.read_codepoint()
            if delim != 0:
                if decoded == delim:
                    self.pos += 1
                    break
            elif decoded <= 32 or decoded == 41:  # ")"
                break
            if decoded == 92:  # "\"
                decoded = self.consume_and_decode_escape_sequence()
                if decoded < 0:
                    return False
            else:
                self.pos += 1
            if decoded < 128 and chr(decoded) in _URL_SAFE:
                self.sb.append(chr(decoded))
            else:
                for octet in _utf8_octets(decoded):
                    self.sb += ["%", _HEX[(octet >> 4) & 0xF], _HEX[octet & 0xF]]
        while self.pos < css_limit:
            ch = css[self.pos]
            if ch != " " and not is_line_terminator(ch):
                break
            self.pos += 1
        if self.pos < css_limit and css[self.pos] == ")":
            self.pos += 1
        self.sb += "')"
        return True

    def read_codepoint(self) -> int:
        """The code point at the cursor, two UTF-16 units as one; the cursor moves past the low unit."""
        css = self.css
        ch = css[self.pos]
        code = ord(ch)
        if 0xD800 <= code <= 0xDBFF and self.pos + 1 < self.css_limit:
            next_ = ord(css[self.pos + 1])
            if 0xDC00 <= next_ <= 0xDFFF:
                self.pos += 1
                return 0x10000 + (((code - 0xD800) << 10) | (next_ - 0xDC00))
        return code


def _utf8_octets(codepoint: int) -> list[int]:
    if codepoint < 0x80:
        return [codepoint]
    if codepoint < 0x800:
        return [0xC0 | ((codepoint >> 6) & 0x1F), 0x80 | (codepoint & 0x3F)]
    if codepoint < 0x10000:
        return [0xE0 | ((codepoint >> 12) & 0xF), 0x80 | ((codepoint >> 6) & 0x3F), 0x80 | (codepoint & 0x3F)]
    return [
        0xF0 | ((codepoint >> 18) & 0x7),
        0x80 | ((codepoint >> 12) & 0x3F),
        0x80 | ((codepoint >> 6) & 0x3F),
        0x80 | (codepoint & 0x3F),
    ]
