"""org.owasp.html.ElementAndAttributePolicyBasedSanitizerPolicy and the attribute policies
FastBee's rich text policy is built from: a regular expression a value must match whole, the URL
protocol filter, the CSS filter (``styling_policy``) and the ``rel`` an ``<a>`` gets.

The policy itself — which element, which attributes, what happens to an element without
attributes — is FastBee's ``RichTextSanitizer`` and lives in
``fastbee/app/common/utils/html/rich_text_sanitizer.py``.
"""

from __future__ import annotations

import re
from typing import Any

from fastbee.owasp import html_sanitizer, strings
from fastbee.owasp.html_lexer import canonical_element_name
from fastbee.owasp.html_text_escaping_mode import is_void_element
from fastbee.owasp.styling_policy import StylingPolicy

SKIPPABLE_ELEMENT_CONTENT = frozenset(
    "script style noscript nostyle noembed noframes iframe object frame frameset title".split()
)


# ------------------------------------------------------------------ attribute policies


class Identity:
    """AttributePolicy.IDENTITY_ATTRIBUTE_POLICY: the value as it is."""

    def apply(self, element_name: str, attribute_name: str, value: str) -> str | None:
        return value


class Matching:
    """HtmlPolicyBuilder.AttributeBuilder.matching(Pattern): the value when it matches whole."""

    def __init__(self, pattern: str):
        # re.ASCII: Java's (?i) and \s are ASCII only
        self.pattern = re.compile(pattern, re.ASCII)

    def apply(self, element_name: str, attribute_name: str, value: str) -> str | None:
        return value if self.pattern.fullmatch(value) is not None else None


class FilterUrlByProtocolAttributePolicy:
    """A URL attribute: the protocol must be one of the allowed ones; the URL is written back
    without its outer spaces and with the characters that could hide one escaped."""

    def __init__(self, protocols: set[str]):
        self.protocols = frozenset(protocols)

    def apply(self, element_name: str, attribute_name: str, value: str) -> str | None:
        url = strings.strip_html_spaces(value)
        for i, ch in enumerate(url):
            if ch in "/?#":  # no protocol
                if url.startswith("//") and not self.allow_protocol_relative_urls():
                    return None
                break
            if ch == ":":
                if strings.to_lower(url[:i]) not in self.protocols:
                    return None
                break
        return normalize_uri(url)

    def allow_protocol_relative_urls(self) -> bool:
        return "http" in self.protocols and "https" in self.protocols


_COLON_LOOKALIKES = {"\u0589": "%d6%89", "\u05c3": "%d7%83", "\u2236": "%e2%88%b6", "\uff1a": "%ef%bc%9a"}
_PAREN_REPLACEMENTS = {"(": "%28", ")": "%29", "{": "%7b", "}": "%7d"}
_CONTROL_REPL = [""] + [f"%{code:02x}" for code in range(1, 0x21)]


def normalize_uri(s: str) -> str:
    """FilterUrlByProtocolAttributePolicy.normalizeUri."""
    n = len(s)
    colons_irrelevant = False
    for i in range(n):
        ch = s[i]
        if ch in "/#?:":
            colons_irrelevant = True
        elif ch in _PAREN_REPLACEMENTS:
            return _normalize_uri_from(s, i, colons_irrelevant)
        elif ch in _COLON_LOOKALIKES:
            if not colons_irrelevant:
                return _normalize_uri_from(s, i, False)
        elif ord(ch) <= 0x20:
            return _normalize_uri_from(s, i, False)
    return s


def _normalize_uri_from(s: str, start: int, colons_irrelevant: bool) -> str:
    out: list[str] = []
    pos = 0
    for i in range(start, len(s)):
        ch = s[i]
        repl = _PAREN_REPLACEMENTS.get(ch)
        if repl is None:
            if ord(ch) >= 0x100 and not colons_irrelevant:
                repl = _COLON_LOOKALIKES.get(ch)
            elif ord(ch) <= 0x20:
                repl = _CONTROL_REPL[ord(ch)]
        if repl is not None:
            out.append(s[pos:i])
            out.append(repl)
            pos = i + 1
    out.append(s[pos:])
    return "".join(out)


# ------------------------------------------------------------------ element policies


class IdentityElement:
    """ElementPolicy.IDENTITY_ELEMENT_POLICY: the element as it is."""

    def apply(self, element_name: str, attrs: list[str]) -> str | None:
        return element_name


class RelsOnLinksPolicy:
    """HtmlPolicyBuilder.requireRelsOnLinks: an ``<a href>`` gets a ``rel`` made of its own values,
    the required ones and, when it has a target, ``noopener noreferrer``."""

    DEFAULT_RELS_ON_TARGETTED_LINKS = ("noopener", "noreferrer")
    DEFAULT_RELS_ON_TARGETTED_LINKS_STR = "noopener noreferrer"

    def __init__(self, extra=(), skip=()):
        self.extra = list(extra)
        self.skip = list(skip)
        self.when_target_present = [
            rel
            for rel in self.DEFAULT_RELS_ON_TARGETTED_LINKS
            if rel not in self.extra and rel not in self.skip
        ]

    @staticmethod
    def _index_of_attribute_value(canon_attr_name: str, attrs: list[str]) -> int:
        for i in range(0, len(attrs), 2):
            if canon_attr_name == attrs[i]:
                return i + 1
        return -1

    def apply(self, element_name: str, attrs: list[str]) -> str | None:
        if self._index_of_attribute_value("href", attrs) >= 0:
            has_target = self._index_of_attribute_value("target", attrs) >= 0
            if has_target or self.extra:
                rel_index = self._index_of_attribute_value("rel", attrs)
                if rel_index < 0 and has_target and not self.extra and not self.skip:
                    rel_value = self.DEFAULT_RELS_ON_TARGETTED_LINKS_STR
                else:
                    values: list[str] = []
                    present: set[str] = set()
                    if rel_index >= 0:
                        rels = attrs[rel_index]
                        left = 0
                        for i in range(len(rels) + 1):
                            if i == len(rels) or strings.is_html_space(rels[i]):
                                if left < i:
                                    lower = strings.to_lower(rels[left:i])
                                    if (not self.skip or lower not in self.skip) and lower not in present:
                                        present.add(lower)
                                        values.append(lower)
                                left = i + 1
                    for rel in self.extra:
                        if rel not in present:
                            values.append(rel)
                            present.add(rel)
                    if has_target:
                        for rel in self.when_target_present:
                            if rel not in present:
                                values.append(rel)
                                present.add(rel)
                    rel_value = " ".join(values)
                if not rel_value:
                    if rel_index >= 0:
                        del attrs[rel_index - 1 : rel_index + 1]
                elif rel_index < 0:
                    attrs += ["rel", rel_value]
                else:
                    attrs[rel_index] = rel_value
        return element_name


# ------------------------------------------------------------------ the policy


class ElementAndAttributePolicies:
    def __init__(
        self, element_name: str, el_policy: Any, attr_policies: dict[str, Any], skip_availability: bool
    ):
        self.element_name = element_name
        self.el_policy = el_policy
        self.attr_policies = attr_policies
        self.skip_availability = skip_availability


def remove_duplicate_attributes(attrs: list[str]) -> None:
    """The first of a repeated attribute name wins; an empty name is dropped."""
    first_letter_mask = 0
    n = len(attrs)
    k = 0
    for i in range(0, n, 2):
        name = attrs[i]
        if not name:
            continue
        first_char_index = ord(name[0]) - ord("a")
        duplicate = False
        if 0 <= first_char_index <= 26:
            first_char_bit = 1 << first_char_index
            if first_letter_mask & first_char_bit == 0:
                first_letter_mask |= first_char_bit
            else:
                duplicate = any(attrs[j] == name for j in range(k - 1, -1, -1))
        else:
            duplicate = any(attrs[j] == name for j in range(k - 1, -1, -1))
        if duplicate:
            continue
        if k != i:
            attrs[k] = name
            attrs[k + 1] = attrs[i + 1]
        k += 2
    if k != n:
        del attrs[k:n]


def apply_policies(
    element_name: str, attrs: list[str], policies: ElementAndAttributePolicies | None
) -> str | None:
    """The attributes without the disallowed ones, then the element policy's say on the element:
    None when the element is dropped."""
    if policies is None:
        return None
    kept: list[str] = []
    for i in range(0, len(attrs), 2):
        name, value = attrs[i], attrs[i + 1]
        attr_policy = policies.attr_policies.get(name)
        if attr_policy is None:
            continue
        adjusted_value = attr_policy.apply(element_name, name, value)
        if adjusted_value is not None:
            kept += [name, adjusted_value]
    attrs[:] = kept
    remove_duplicate_attributes(attrs)
    adjusted_element_name = policies.el_policy.apply(element_name, attrs)
    if adjusted_element_name is not None:
        adjusted_element_name = canonical_element_name(adjusted_element_name)
    return adjusted_element_name


class ElementAndAttributePolicyBasedSanitizerPolicy(html_sanitizer.Policy):
    def __init__(
        self, out, el_and_attr_policies: dict[str, ElementAndAttributePolicies], allowed_text_containers
    ):
        self.out = out
        self.el_and_attr_policies = dict(el_and_attr_policies)
        self.allowed_text_containers = frozenset(allowed_text_containers)
        self.skip_text = True
        self.open_element_stack: list[str | None] = []  # the element asked for and the one written, per level

    def open_document(self) -> None:
        self.skip_text = False
        self.open_element_stack.clear()
        self.out.open_document()

    def close_document(self) -> None:
        for i in range(len(self.open_element_stack) - 1, -1, -2):
            tag_name_to_close = self.open_element_stack[i]
            if tag_name_to_close is not None:
                self.out.close_tag(tag_name_to_close)
        self.open_element_stack.clear()
        self.skip_text = True
        self.out.close_document()

    def text(self, text_chunk: str) -> None:
        # FastBee's policy allows neither style nor script, so no text is ever inside such an
        # element: HtmlSanitizer's stripDisallowedTags cannot be reached and is not ported.
        if not self.skip_text:
            self.out.text(text_chunk)

    def open_tag(self, element_name: str, attrs: list[str]) -> None:
        policies = self.el_and_attr_policies.get(element_name)
        adjusted_element_name = apply_policies(element_name, attrs, policies)
        if adjusted_element_name is not None and not (not attrs and policies.skip_availability):
            self.write_open_tag(policies, adjusted_element_name, attrs)
            return
        self.defer_open_tag(element_name)

    def close_tag(self, element_name: str) -> None:
        stack = self.open_element_stack
        n = len(stack)
        i = n
        while i > 0:
            i -= 2
            if element_name == stack[i]:
                for j in range(n - 1, i, -2):
                    tag_name_to_close = stack[j]
                    if tag_name_to_close is not None:
                        self.out.close_tag(tag_name_to_close)
                del stack[i:n]
                break
        self.skip_text = False
        for i in range(len(stack) - 1, -1, -2):
            adjusted_name = stack[i]
            if adjusted_name is not None:
                self.skip_text = adjusted_name not in self.allowed_text_containers
                break

    def write_open_tag(
        self, policies: ElementAndAttributePolicies, adjusted_element_name: str, attrs: list[str]
    ) -> None:
        if not is_void_element(adjusted_element_name):
            self.open_element_stack += [policies.element_name, adjusted_element_name]
            self.skip_text = adjusted_element_name not in self.allowed_text_containers
        self.out.open_tag(adjusted_element_name, attrs)

    def defer_open_tag(self, element_name: str) -> None:
        """A dropped element: remembered, so that its end tag closes nothing it should not and
        so that the text of an element whose content is never shown stays hidden."""
        if not is_void_element(element_name):
            self.open_element_stack += [element_name, None]
        self.skip_text = element_name in SKIPPABLE_ELEMENT_CONTENT


__all__ = [
    "ElementAndAttributePolicyBasedSanitizerPolicy",
    "ElementAndAttributePolicies",
    "FilterUrlByProtocolAttributePolicy",
    "Identity",
    "IdentityElement",
    "Matching",
    "RelsOnLinksPolicy",
    "StylingPolicy",
    "apply_policies",
    "remove_duplicate_attributes",
]
