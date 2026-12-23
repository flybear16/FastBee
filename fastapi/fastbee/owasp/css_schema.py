"""org.owasp.html.CssSchema: which CSS properties may be written, and with what kinds of values.

A ``Property`` says by its bits whether a value may be a quantity (``5px``), a negative one, a
``#hash``, a string, a ``url()``, any word, a unicode range, lists the words and punctuation that
are allowed as literals, and names the properties a function's arguments are read as.  The
default schema is read from ``owasp_data.json``; the property objects are kept one per Java
object, because the styling policy compares them by reference.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from fastbee.owasp.strings import to_lower

DATA = Path(__file__).resolve().parent / "owasp_data.json"

BIT_QUANTITY = 1
BIT_HASH_VALUE = 2
BIT_NEGATIVE = 4
BIT_STRING = 8
BIT_URL = 16
BIT_UNRESERVED_WORD = 64
BIT_UNICODE_RANGE = 128


class Property:
    __slots__ = ("bits", "literals", "fn_keys")

    def __init__(self, bits: int, literals, fn_keys: dict[str, str]):
        self.bits = bits
        self.literals = frozenset(literals)
        self.fn_keys = dict(fn_keys)


class CssSchema:
    def __init__(self, properties: dict[str, Property], disallowed: Property):
        self.properties = properties
        self.disallowed = disallowed

    def allowed_properties(self):
        return self.properties.keys()

    def for_key(self, property_name: str) -> Property:
        """The definition of a property, by its lower-cased name or without its vendor prefix."""
        property_name_canon = to_lower(property_name)
        prop = self.properties.get(property_name_canon)
        if prop is not None:
            return prop
        if property_name_canon.startswith("-"):
            bare = _strip_vendor_prefix(property_name_canon)
            if bare is None:
                return self.disallowed
            prop = self.properties.get(bare)
            if prop is not None:
                return prop
        return self.disallowed


def _strip_vendor_prefix(css_keyword: str) -> str | None:
    prefix_len = 0
    if len(css_keyword) >= 2:
        second = css_keyword[1]
        if second == "m":
            if css_keyword.startswith("-ms-"):
                prefix_len = 4
            elif css_keyword.startswith("-moz-"):
                prefix_len = 5
        elif second == "o":
            if css_keyword.startswith("-o-"):
                prefix_len = 3
        elif second == "w":
            if css_keyword.startswith("-webkit-"):
                prefix_len = 8
    return None if prefix_len == 0 else css_keyword[prefix_len:]


@functools.cache
def default() -> CssSchema:
    """CssSchema.DEFAULT, as the jar FastBee bundles defines it."""
    data = json.loads(DATA.read_text("utf-8"))
    objects: dict[int, Property] = {}

    def shared(identity: int, bits: int, literals: list, fn_keys: dict) -> Property:
        if identity not in objects:
            objects[identity] = Property(bits, literals, fn_keys)
        return objects[identity]

    properties = {
        name: shared(identity, bits, literals, fn_keys)
        for name, bits, literals, fn_keys, identity in data["cssProperties"]
    }
    disallowed = shared(data["cssDisallowed"], 0, [], {})
    return CssSchema(properties, disallowed)
