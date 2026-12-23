"""org.owasp.html.HtmlStreamRenderer: writes the events a policy lets through back out as HTML.

An element name is written lower-cased (and ``xmp``, ``listing`` and ``plaintext`` as ``pre``),
an attribute as ``name="value"`` with the value escaped, a void element with `` />``, and text
escaped by the mode of the element it is in: as PCDATA, or as RCDATA when the element's content
is text only.
"""

from __future__ import annotations

from fastbee.owasp import encoding, html_text_escaping_mode
from fastbee.owasp.html_lexer import canonical_attribute_name, canonical_element_name
from fastbee.owasp.strings import region_matches_ignore_case

_PCDATA = html_text_escaping_mode.HtmlTextEscapingMode.PCDATA
_RCDATA = html_text_escaping_mode.HtmlTextEscapingMode.RCDATA
_VOID = html_text_escaping_mode.HtmlTextEscapingMode.VOID
_CDATA = html_text_escaping_mode.HtmlTextEscapingMode.CDATA
_CDATA_SOMETIMES = html_text_escaping_mode.HtmlTextEscapingMode.CDATA_SOMETIMES
_PLAIN_TEXT = html_text_escaping_mode.HtmlTextEscapingMode.PLAIN_TEXT

_TAG_ENDS = frozenset("\t\n\f\r />")
FOREIGN_CONTENT_ROOT_ELEMENT_NAMES = frozenset({"svg", "math"})


def is_valid_html_name(name: str) -> bool:
    """A letter, digit, ``-``, ``_`` or one ``:`` between others, at most 128 code units."""
    n = len(name)
    if n == 0 or n > 128:
        return False
    is_namespaced = False
    for i, ch in enumerate(name):
        if ch == ":":
            if is_namespaced or i == 0 or i + 1 == n:
                return False
            is_namespaced = True
        elif ch == "-" or ch == "_":
            if i == 0 or i + 1 == n:
                return False
        elif ch <= "9":
            if i == 0 or ch < "0":
                return False
        elif "A" <= ch <= "z":
            if "Z" < ch < "a":  # the six characters between the cases
                return False
        else:
            return False
    return True


def safe_name(unsafe_element_name: str) -> str:
    element_name = canonical_element_name(unsafe_element_name)
    if len(element_name) == 3 and element_name == "xmp":
        return "pre"
    if len(element_name) == 7 and element_name == "listing":
        return "pre"
    if len(element_name) == 9 and element_name == "plaintext":
        return "pre"
    return element_name


def _is_tag_end(ch: str) -> bool:
    return ch in _TAG_ENDS


def _check_html_cdata_closeable(local_name: str, sb: str) -> int:
    """The offset in the raw text of a markup construct that would let the content escape its
    element (a nested comment, the element's own name), else -1."""
    inner_start = -1
    n = len(sb)
    for i in range(n):
        ch = sb[i]
        if ch == "<":
            if i + 3 < n and sb[i + 1] == "!":
                if sb[i + 2] == "-" and sb[i + 3] == "-":
                    if inner_start >= 0:
                        return i  # nesting
                    inner_start = i
            else:  # an embedded <script or </script
                start = i + 1
                if start + 1 < n and sb[start] == "/":
                    start += 1
                elif inner_start < 0:
                    continue
                end = start + len(local_name)
                if (
                    end <= n
                    and region_matches_ignore_case(sb, start, local_name, 0, end - start)
                    and (end == n or _is_tag_end(sb[end]))
                ):
                    return i
        elif ch == ">":
            if i >= 2 and sb[i - 2] == "-" and sb[i - 1] == "-":
                if inner_start < 0:
                    return i - 2
                if inner_start + 6 > i:
                    return inner_start
                inner_start = -1
    return inner_start


class HtmlStreamRenderer:
    def __init__(self, output: list[str]):
        self.output = output  # the Appendable: a list the text is added to
        self.last_tag_opened: str | None = None
        self.pending_unescaped: list[str] | None = None
        self.escaping_mode = _PCDATA
        self.open = False
        self.foreign_content_depth = 0

    def _append(self, text: str) -> None:
        self.output.extend(text)

    def open_document(self) -> None:
        if self.open:
            raise RuntimeError("the document is open")
        self.open = True

    def close_document(self) -> None:
        if not self.open:
            raise RuntimeError("the document is not open")
        if self.pending_unescaped is not None:
            self.close_tag(self.last_tag_opened)
        self.open = False

    def is_document_open(self) -> None:
        return self.open

    def open_tag(self, element_name: str, attrs: list[str]) -> None:
        self.write_open_tag(element_name, attrs)

    def write_open_tag(self, unsafe_element_name: str, attrs: list[str]) -> None:
        if not self.open:
            raise RuntimeError("the document is not open")
        element_name = safe_name(unsafe_element_name)
        if not is_valid_html_name(element_name):
            return  # "Invalid element name": the handler does nothing
        if self.pending_unescaped is not None:
            return  # "Tag content cannot appear inside CDATA element"
        if element_name in FOREIGN_CONTENT_ROOT_ELEMENT_NAMES:
            self.foreign_content_depth += 1
        tentative_escaping_mode = html_text_escaping_mode.get_mode_for_tag(element_name)
        if self.foreign_content_depth == 0:
            self.escaping_mode = tentative_escaping_mode
        elif tentative_escaping_mode in (_PCDATA, _VOID):
            self.escaping_mode = tentative_escaping_mode
        else:  # escape special characters but do not allow tags
            self.escaping_mode = _RCDATA
        if self.escaping_mode in (_CDATA_SOMETIMES, _CDATA, _PLAIN_TEXT):
            self.last_tag_opened = element_name
            self.pending_unescaped = []
        self._append("<" + element_name)
        for name, value in zip(attrs[::2], attrs[1::2]):
            name = canonical_attribute_name(name)
            if not is_valid_html_name(name):
                continue  # "Invalid attr name"
            self._append(f' {name}="')
            encoding.encode_html_attrib_onto(value, self.output)
            if "`" in value:
                self._append(" ")
            self._append('"')
        if html_text_escaping_mode.is_void_element(element_name):
            self._append(" /")
        self._append(">")

    def close_tag(self, element_name: str) -> None:
        self.write_close_tag(safe_name(element_name))

    def write_close_tag(self, uncanon_element_name: str) -> None:
        if not self.open:
            raise RuntimeError("the document is not open")
        element_name = canonical_element_name(uncanon_element_name)
        if not is_valid_html_name(element_name):
            return  # "Invalid element name"
        if self.foreign_content_depth != 0 and element_name in FOREIGN_CONTENT_ROOT_ELEMENT_NAMES:
            self.foreign_content_depth -= 1
        if self.pending_unescaped is not None:
            if self.last_tag_opened != element_name:
                return  # "Tag content cannot appear inside CDATA element"
            content = encoding.strip_banned_codeunits("".join(self.pending_unescaped))
            self.pending_unescaped = None
            if _check_html_cdata_closeable(self.last_tag_opened, content) == -1:
                self._append(content)
            # else "Invalid CDATA text content": the content is dropped
            if element_name == "plaintext":
                return
        self._append(f"</{element_name}>")

    def text(self, text: str) -> None:
        self.write_text(text)

    def write_text(self, text: str) -> None:
        if not self.open:
            raise RuntimeError("the document is not open")
        if self.pending_unescaped is not None:
            self.pending_unescaped.append(text)
        elif self.escaping_mode == _RCDATA:
            encoding.encode_rcdata_onto(text, self.output)
        else:
            encoding.encode_pcdata_onto(text, self.output)
