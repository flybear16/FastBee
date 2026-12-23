"""org.owasp.html.HtmlSanitizer: the loop that turns tokens into the events a policy receives.

A ``Policy`` is the event receiver: ``open_document``, ``text``, ``open_tag``, ``close_tag`` and
``close_document``.  For FastBee it is the policy of ``policies.py`` wrapped in the tag balancer
and writing through the renderer, all assembled by ``sanitize``.
"""

from __future__ import annotations

from fastbee.owasp import encoding, html_lexer
from fastbee.owasp._java import utf16
from fastbee.owasp.html_lexer import HtmlLexer, HtmlTokenType

NESTING_LIMIT = 256  # HtmlSanitizer.initializePolicy: clear of WebKit's 512, well above the wild


class Policy:
    def open_document(self) -> None:
        raise NotImplementedError

    def close_document(self) -> None:
        raise NotImplementedError

    def text(self, text_chunk: str) -> None:
        raise NotImplementedError

    def open_tag(self, element_name: str, attrs: list[str]) -> None:
        raise NotImplementedError

    def close_tag(self, element_name: str) -> None:
        raise NotImplementedError


def strip_quotes(encoded_attribute_value: str) -> str:
    """The quotes around an attribute value: both when they match, else only the closing one."""
    n = len(encoded_attribute_value)
    if n > 0:
        last = encoded_attribute_value[-1]
        if last == '"' or last == "'":
            start = 0
            if n != 1 and last == encoded_attribute_value[0]:
                start = 1
            # else: browsers deal with a missing left quote <img src=foo.png">, not with a missing right one
            return encoded_attribute_value[start : n - 1]
    return encoded_attribute_value


def events(html_content: str):
    """The tokens of the text as the policy sees them, in order: ("text", text),
    ("open", name, attrs) and ("close", name).  Comments, declarations, processing instructions
    and the like are dropped on the way."""
    lexer = HtmlLexer(html_content)
    while lexer.has_next():
        token = lexer.next()
        kind = token.type
        if kind == HtmlTokenType.TEXT:
            yield ("text", encoding.decode_html(html_content[token.start : token.end], False))
        elif kind == HtmlTokenType.UNESCAPED:
            yield ("text", encoding.strip_banned_codeunits(html_content[token.start : token.end]))
        elif kind == HtmlTokenType.TAGBEGIN:
            if html_content[token.start + 1] == "/":  # a close tag
                yield (
                    "close",
                    html_lexer.canonical_element_name(html_content[token.start + 2 : token.end]),
                )
                while lexer.has_next() and lexer.next().type != HtmlTokenType.TAGEND:
                    pass  # skip the tokens until the ">"
            else:
                attrs: list[str] = []
                attrs_ready_for_name = True
                while lexer.has_next():
                    body = lexer.next()
                    if body.type == HtmlTokenType.ATTRNAME:
                        if not attrs_ready_for_name:  # the last attribute had no value
                            attrs.append(attrs[-1])
                        else:
                            attrs_ready_for_name = False
                        attrs.append(html_lexer.canonical_attribute_name(html_content[body.start : body.end]))
                    elif body.type == HtmlTokenType.ATTRVALUE:
                        raw = strip_quotes(html_content[body.start : body.end])
                        attrs.append(encoding.decode_html(raw, True))
                        attrs_ready_for_name = True
                    elif body.type == HtmlTokenType.TAGEND:
                        break
                if not attrs_ready_for_name:
                    attrs.append(attrs[-1])
                yield (
                    "open",
                    html_lexer.canonical_element_name(html_content[token.start + 1 : token.end]),
                    attrs,
                )


def sanitize(html: str | None, policy: Policy) -> None:
    """HtmlSanitizer.sanitize: the events of ``html`` (Python text) through ``policy``."""
    html_content = utf16(html) if html is not None else ""
    policy.open_document()
    for event in events(html_content):
        if event[0] == "text":
            policy.text(event[1])
        elif event[0] == "open":
            policy.open_tag(event[1], event[2])
        else:
            policy.close_tag(event[1])
    policy.close_document()
