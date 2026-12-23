"""org.owasp.html.TagBalancingHtmlStreamEventReceiver: the tag balancer between the lexer's events
and the policy.

It keeps the open elements and gives the policy the tags a browser would have built: implied
elements opened (``<li>`` inside ``<ul>``), an element that cannot contain the next one closed,
a close tag closing the elements opened since, headers closed by any header's end tag, and the
whitespace between elements dropped where the content model does not allow text.
"""

from __future__ import annotations

import sys

from fastbee.owasp import html_element_tables, html_text_escaping_mode
from fastbee.owasp.html_element_tables import TEXT_NODE
from fastbee.owasp.html_lexer import canonical_element_name
from fastbee.owasp.strings import is_html_space

METADATA = html_element_tables.get()
A_TAG = METADATA.index_for_name("a")
BODY_TAG = METADATA.index_for_name("body")

_IN, _BUTTON, _LIST_ITEM, _TABLE, _SELECT = 1, 2, 4, 8, 16
_ALL_SCOPES = _IN | _BUTTON | _LIST_ITEM | _TABLE | _SELECT


def _scopes_by_element() -> list[int]:
    n = METADATA.n_element_types()
    scopes = [0] * n
    in_scope = ["applet", "caption", "html", "table", "td", "th", "marquee", "object", "template"]
    for name in in_scope:
        scopes[METADATA.index_for_name(name)] |= _IN
    for names in (["dir", "ol", "ul"], in_scope):
        for name in names:
            scopes[METADATA.index_for_name(name)] |= _LIST_ITEM
    for names in (["button"], in_scope):
        for name in names:
            scopes[METADATA.index_for_name(name)] |= _BUTTON
    for name in ["html", "table", "template"]:
        scopes[METADATA.index_for_name(name)] |= _TABLE
    scopes = [scope | _SELECT for scope in scopes]
    for name in ["optgroup", "option"]:
        scopes[METADATA.index_for_name(name)] &= ~_SELECT
    for name in ["noembed", "noframes", "noscript"]:
        scopes[METADATA.index_for_name(name)] = _ALL_SCOPES
    return scopes


SCOPES_BY_ELEMENT = _scopes_by_element()


def _scope_for_end_tag() -> list[int]:
    scopes = [_IN] * METADATA.n_element_types()
    for name in "caption col colgroup table tbody tfoot thead tr td th".split():
        scopes[METADATA.index_for_name(name)] = _TABLE
    scopes[METADATA.index_for_name("select")] = _SELECT
    scopes[METADATA.index_for_name("p")] = _BUTTON  # really
    scopes[METADATA.index_for_name("li")] = _LIST_ITEM
    return scopes


SCOPE_FOR_END_TAG = _scope_for_end_tag()

TRANSPARENT = frozenset(
    METADATA.index_for_name(name) for name in "a audio canvas del ins map object video".split()
)


def is_inter_element_whitespace(text: str) -> bool:
    return all(is_html_space(ch) for ch in text)


def _is_header_element_name(canon_element_name: str) -> bool:
    return (
        len(canon_element_name) == 2
        and chr(ord(canon_element_name[0]) | 32) == "h"
        and canon_element_name[1] <= "9"
    )


def _has_special_text_mode(element_index: int) -> bool:
    mode = html_text_escaping_mode.get_mode_for_tag(METADATA.canon_name_for_index(element_index))
    return mode not in (
        html_text_escaping_mode.HtmlTextEscapingMode.PCDATA,
        html_text_escaping_mode.HtmlTextEscapingMode.VOID,
    )


class TagBalancingHtmlStreamEventReceiver:
    def __init__(self, underlying):
        self.underlying = underlying
        self.nesting_limit = sys.maxsize
        self.open_elements: list[int] = []
        self.to_resume_in_reverse: list[int] = []

    def set_nesting_limit(self, limit: int) -> None:
        if len(self.open_elements) > limit:
            raise RuntimeError("nesting limit below the open elements")
        self.nesting_limit = limit

    def open_document(self) -> None:
        self.underlying.open_document()

    def close_document(self) -> None:
        for i in range(min(self.nesting_limit, len(self.open_elements)) - 1, -1, -1):
            self.underlying.close_tag(METADATA.canon_name_for_index(self.open_elements[i]))
        self.open_elements.clear()
        self.to_resume_in_reverse.clear()
        self.underlying.close_document()

    def open_tag(self, element_name: str, attrs: list[str]) -> None:
        canon_element_name = canonical_element_name(element_name)
        el_index = METADATA.index_for_name(canon_element_name)
        if el_index == UNRECOGNIZED_TAG:
            if len(self.open_elements) < self.nesting_limit:
                self.underlying.open_tag(element_name, attrs)
            return
        self.prepare_for_content(el_index)
        if len(self.open_elements) < self.nesting_limit:
            self.underlying.open_tag(METADATA.canon_name_for_index(el_index), attrs)
            if not html_text_escaping_mode.is_void_element(canon_element_name):
                self.open_elements.append(el_index)

    def prepare_for_content(self, el_index: int) -> None:
        """Make the top of the stack one that may contain ``el_index``, opening what HTML implies
        on the way and closing, in order, what cannot stay open; then resume what was closed
        only for the element before this one."""
        open_elements = self.open_elements
        n_open = len(open_elements)
        top = open_elements[n_open - 1] if n_open else BODY_TAG
        implied_el_indices = METADATA.implied_elements(top, el_index)
        if implied_el_indices:
            start_pos = 0
            for i, implied_el_index in enumerate(implied_el_indices):
                if implied_el_index == top:
                    start_pos = i + 1
                    break
            for implied_el_index in implied_el_indices[start_pos:]:
                self.underlying.open_tag(METADATA.canon_name_for_index(implied_el_index), [])
                open_elements.append(implied_el_index)
                top = implied_el_index
                n_open += 1
        if n_open != 0:
            top = open_elements[n_open - 1]
            while True:
                can_contain = self._can_contain(el_index, top, n_open - 1) and not (
                    el_index == A_TAG and A_TAG in open_elements
                )
                if can_contain:
                    break
                if len(open_elements) < self.nesting_limit:
                    self.underlying.close_tag(METADATA.canon_name_for_index(top))
                n_open -= 1
                open_elements.pop()
                if METADATA.resumable(top) and top != el_index:
                    self.to_resume_in_reverse.append(top)
                if n_open == 0:
                    break
                top = open_elements[n_open - 1]
        while self.to_resume_in_reverse:
            to_resume = self.to_resume_in_reverse[-1]
            n_open = len(open_elements)
            if (
                n_open == 0 or self._can_contain(to_resume, open_elements[n_open - 1], n_open)
            ) and self._can_contain(el_index, to_resume, n_open):
                self.to_resume_in_reverse.pop()
                if len(open_elements) < self.nesting_limit:
                    self.underlying.open_tag(METADATA.canon_name_for_index(to_resume), [])
                open_elements.append(to_resume)
            else:
                break

    def _can_contain(self, child: int, container: int, container_index_on_stack: int) -> bool:
        if container_index_on_stack < 0:
            raise ValueError("negative container index")
        if child == TEXT_NODE and _has_special_text_mode(container):
            select_element_index = METADATA.index_for_name("select")
            for i in range(container_index_on_stack - 1, -1, -1):
                if select_element_index == self.open_elements[i]:
                    return False
        anc = container
        anc_index_on_stack = container_index_on_stack
        while True:
            if METADATA.can_contain(anc, child):
                return True
            if anc not in TRANSPARENT:
                return False
            if anc_index_on_stack == 0:
                return METADATA.can_contain(BODY_TAG, child)
            anc_index_on_stack -= 1
            anc = self.open_elements[anc_index_on_stack]

    def close_tag(self, element_name: str) -> None:
        canon_element_name = canonical_element_name(element_name)
        el_index = METADATA.index_for_name(canon_element_name)
        if el_index == UNRECOGNIZED_TAG:  # an unrecognized end tag goes through
            if len(self.open_elements) < self.nesting_limit:
                self.underlying.close_tag(element_name)
            return
        open_elements = self.open_elements
        blocking_scopes = SCOPE_FOR_END_TAG[el_index]
        index = -1
        if _is_header_element_name(canon_element_name):
            for i in range(len(open_elements) - 1, -1, -1):
                open_element_index = open_elements[i]
                if _is_header_element_name(METADATA.canon_name_for_index(open_element_index)):
                    el_index = open_element_index
                    index = i
                    break
                if SCOPES_BY_ELEMENT[open_element_index] & blocking_scopes:
                    break
        else:
            for i in range(len(open_elements) - 1, -1, -1):
                open_element_index = open_elements[i]
                if open_element_index == el_index:
                    index = i
                    break
                if SCOPES_BY_ELEMENT[open_element_index] & blocking_scopes:
                    break
        if index < 0:
            return  # do not close what was not opened
        last = len(open_elements) - 1
        while last > index:
            unclosed = open_elements.pop(last)
            if last + 1 < self.nesting_limit:
                self.underlying.close_tag(METADATA.canon_name_for_index(unclosed))
            if METADATA.resumable(unclosed):
                self.to_resume_in_reverse.append(unclosed)
            last -= 1
        if len(open_elements) < self.nesting_limit:
            self.underlying.close_tag(METADATA.canon_name_for_index(el_index))
        open_elements.pop()

    def text(self, text: str) -> None:
        if is_inter_element_whitespace(text):
            if self.open_elements:
                top = self.open_elements[-1]
                if not METADATA.can_contain_text(top) or METADATA.implied_elements(top, A_TAG):
                    return
        else:
            self.prepare_for_content(TEXT_NODE)
        if len(self.open_elements) < self.nesting_limit:
            self.underlying.text(text)


UNRECOGNIZED_TAG = METADATA.custom_index  # what a name HTML does not know maps to
