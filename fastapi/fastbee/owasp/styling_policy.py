"""org.owasp.html.StylingPolicy: the ``style`` attribute, its declarations filtered by the CSS schema.

Every declaration is read as tokens; each token is written when the property's definition allows
its kind: a quantity, a literal word or punctuation, a hash, a string of words in quotes, a
``url()`` whose address the rewriter passes.  A property left without a value is dropped, and so
is the whole attribute when nothing is left.
"""

from __future__ import annotations

from typing import Callable

from fastbee.owasp import css_grammar, css_schema
from fastbee.owasp.css_schema import BIT_NEGATIVE, BIT_QUANTITY, BIT_STRING, BIT_UNRESERVED_WORD, BIT_URL
from fastbee.owasp.strings import strip_html_spaces, to_lower

IDENT_TO_STRING = BIT_UNRESERVED_WORD | BIT_STRING


class StylingPolicy:
    def __init__(self, schema: css_schema.CssSchema, url_rewriter: Callable[[str], str | None]):
        self.css_schema = schema
        self.url_rewriter = url_rewriter

    def apply(self, element_name: str, attribute_name: str, value: str) -> str | None:
        return self.sanitize_css_properties(value) if value is not None else None

    def sanitize_css_properties(self, style: str) -> str | None:
        return _Filter(self.css_schema, self.url_rewriter).run(style)

    def __eq__(self, other):
        return isinstance(other, StylingPolicy) and self.css_schema == other.css_schema

    def __hash__(self):
        return hash(self.css_schema)


class _Filter(css_grammar.PropertyHandler):
    def __init__(self, schema: css_schema.CssSchema, url_rewriter: Callable[[str], str | None]):
        self.schema = schema
        self.url_rewriter = url_rewriter
        self.out: list[str] = []
        self.css_property = schema.disallowed
        self.css_properties: list[css_schema.Property] = []
        self.has_tokens = False
        self.in_quoted_idents = False
        self.last_token: str | None = None

    def run(self, style: str) -> str | None:
        css_grammar.parse_property_group(style, self)
        return "".join(self.out) if self.out else None

    def emit_token(self, token: str) -> None:
        self.close_quoted_idents()
        if self.has_tokens:
            self.out.append(" ")
        self.out.append(token)
        self.has_tokens = True

    def close_quoted_idents(self) -> None:
        if self.in_quoted_idents:
            self.out.append("'")
            self.in_quoted_idents = False

    def sanitize_and_append_url(self, url_content: str) -> None:
        if len(url_content) < 1024:
            rewritten = self.url_rewriter(url_content)
            if rewritten:
                if self.has_tokens:
                    self.out.append(" ")
                self.out += ["url('", rewritten, "')"]
                self.has_tokens = True

    def start_property(self, property_name: str) -> None:
        self.css_properties.clear()
        self.css_property = self.schema.for_key(property_name)
        self.has_tokens = False
        self.property_start = len(self.out)
        if self.out:
            self.out.append(";")
        self.out += [property_name, ":"]

    def start_function(self, uncanon_token: str) -> None:
        self.close_quoted_idents()
        self.css_properties.append(self.css_property)
        token = to_lower(uncanon_token)
        key = self.css_property.fn_keys.get(token)
        self.css_property = self.schema.for_key(key) if key is not None else self.schema.disallowed
        if self.css_property is not self.schema.disallowed:
            self.emit_token(token)
        self.last_token = token

    def quoted_string(self, token: str) -> None:
        self.close_quoted_idents()
        meaning = self.css_property.bits & (BIT_UNRESERVED_WORD | BIT_URL)
        if meaning & (meaning - 1) == 0:  # the meaning is unambiguous
            if (
                meaning == BIT_UNRESERVED_WORD
                and len(token) > 2
                and _is_alphanumeric_or_space_or_hyphen(token, 1, len(token) - 1)
            ):
                self.emit_token(to_lower(token))
            elif meaning == BIT_URL:
                self.sanitize_and_append_url(css_grammar.css_content(token))
        self.last_token = token

    def url(self, token: str) -> None:
        self.close_quoted_idents()
        if self.css_property.bits & BIT_URL:
            url_content = css_grammar.css_content(strip_html_spaces(token[4 : len(token) - 1]))
            self.sanitize_and_append_url(url_content)
        self.last_token = token

    def quantity(self, token: str) -> None:
        test = BIT_NEGATIVE if token.startswith("-") else BIT_QUANTITY
        if self.css_property.bits & test or token in self.css_property.literals:
            self.emit_token(token)
        self.last_token = token

    def punctuation(self, token: str) -> None:
        self.close_quoted_idents()
        if token in self.css_property.literals:
            self.emit_token(token)
        self.last_token = token

    def identifier(self, uncanon_token: str) -> None:
        token = to_lower(uncanon_token)
        if self.last_token == "!" and token == "important":
            self.emit_token("!important")
        elif token in self.css_property.literals:
            self.emit_token(token)
        elif self.css_property.bits & IDENT_TO_STRING == IDENT_TO_STRING:
            if not self.in_quoted_idents:
                self.in_quoted_idents = True
                if self.has_tokens:
                    self.out.append(" ")
                self.out.append("'")
                self.has_tokens = True
            else:
                self.out.append(" ")
            self.out.append(token)
        self.last_token = token

    def hash(self, token: str) -> None:
        self.close_quoted_idents()
        if self.css_property.bits & css_schema.BIT_HASH_VALUE:
            self.emit_token(to_lower(token))
        self.last_token = token

    def end_property(self) -> None:
        if not self.has_tokens:
            del self.out[self.property_start :]
        else:
            self.close_quoted_idents()
        self.last_token = None

    def end_function(self, token: str) -> None:
        if self.css_property is not self.schema.disallowed:
            self.emit_token(")")
        self.css_property = self.css_properties.pop()
        self.last_token = ")"


def _is_alphanumeric_or_space_or_hyphen(token: str, start: int, end: int) -> bool:
    for i in range(start, end):
        ch = token[i]
        code = ord(ch)
        if code <= 0x20:
            if ch != "\t" and ch != " ":
                return False
        else:
            lower = chr(code | 32)
            if not ("0" <= lower <= "9" or "a" <= lower <= "z" or ch == "-"):
                return False
    return True
