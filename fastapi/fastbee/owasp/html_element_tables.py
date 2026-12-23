"""org.owasp.html.HtmlElementTables: the HTML5 content model the tag balancer works with.

The tables are read from ``owasp_data.json`` (dumped from ``HtmlElementTables.get()``): the
canonical element names by index, which element can contain which (``-1`` is a text node), the
elements a browser would imply between two, and which elements may be resumed after a close tag
or may contain text.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from fastbee.owasp.html_lexer import canonical_element_name

DATA = Path(__file__).resolve().parent / "owasp_data.json"
TEXT_NODE = -1


class HtmlElementTables:
    def __init__(self, data: dict):
        self.names: list[str] = data["names"]
        self.custom_index = self.names.index(data["custom"])
        self._can_contain = [frozenset(children) for children in data["canContain"]]
        self._implied = {
            tuple(int(x) for x in key.split(":")): tuple(value) for key, value in data["implied"].items()
        }
        self._resumable = [bool(flags[0]) for flags in data["resumableText"]]
        self._can_contain_text = [bool(flags[1]) for flags in data["resumableText"]]

    def n_element_types(self) -> int:
        return len(self.names)

    def index_for_name(self, canon_name: str) -> int:
        """The index of the element, or that of the custom element for a name HTML does not know."""
        try:
            return self.names.index(canon_name)
        except ValueError:
            return self.custom_index

    def canon_name_for_index(self, index: int) -> str:
        return self.names[index]

    def can_contain(self, anc: int, desc: int) -> bool:
        return desc in self._can_contain[anc]

    def can_contain_text(self, index: int) -> bool:
        return self._can_contain_text[index]

    def resumable(self, index: int) -> bool:
        return self._resumable[index]

    def implied_elements(self, anc: int, desc: int) -> tuple[int, ...]:
        return self._implied.get((anc, desc), ())


@functools.cache
def get() -> HtmlElementTables:
    return HtmlElementTables(json.loads(DATA.read_text("utf-8"))["elementTables"])


def index_for_name(name: str) -> int:
    return get().index_for_name(canonical_element_name(name))
