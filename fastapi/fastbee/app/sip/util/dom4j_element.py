"""org.dom4j.Element as the SIP handlers use it (dom4j 2.x), over xml.etree: the name, the text
of an element's own content, a child by name, the children, the attributes."""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from typing import Iterator


def _name(node) -> str:
    return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


class Dom4jAttribute:
    def __init__(self, name: str, value: str) -> None:
        self.name, self.value = name, value

    def getName(self) -> str:  # noqa: N802
        return self.name

    def getValue(self) -> str:  # noqa: N802
        return self.value


class Dom4jElement:
    def __init__(self, node, parent: "Dom4jElement | None" = None) -> None:
        self._node = node
        self._parent = parent

    def getName(self) -> str:  # noqa: N802
        return _name(self._node)

    def getText(self) -> str:  # noqa: N802
        """Element.getText(): the text and CDATA among this element's own content nodes."""
        return "".join([self._node.text or ""] + [child.tail or "" for child in self._node])

    def getTextTrim(self) -> str:  # noqa: N802
        return self.getText().strip()

    def getStringValue(self) -> str:  # noqa: N802
        return "".join(self._node.itertext())

    def element(self, name: str) -> "Dom4jElement | None":  # noqa: N802
        for child in self._node:
            if _name(child) == name:
                return Dom4jElement(child, self)
        return None

    def elements(self, name: str | None = None) -> list["Dom4jElement"]:  # noqa: N802
        return [Dom4jElement(child, self) for child in self._node if name is None or _name(child) == name]

    def elementIterator(self, name: str | None = None) -> Iterator["Dom4jElement"]:  # noqa: N802
        return iter(self.elements(name))

    def attributeValue(self, name: str) -> str | None:  # noqa: N802
        return self._node.get(name)

    def attributes(self) -> list[Dom4jAttribute]:  # noqa: N802
        return [Dom4jAttribute(key, value) for key, value in self._node.attrib.items()]

    def getParent(self) -> "Dom4jElement | None":  # noqa: N802
        return self._parent

    def asXML(self) -> str:  # noqa: N802
        return ElementTree.tostring(self._node, encoding="unicode")

    def __repr__(self) -> str:
        return f"<Dom4jElement {self.getName()!r}>"


def read_xml(data: bytes, encoding: str) -> Dom4jElement | None:
    """SAXReader.read over the bytes, with the reader's encoding, doctype declarations disallowed
    and external entities off: a DOCTYPE is the SAXException the feature raises, a malformed
    document the DocumentException; None for an empty document (document == null)."""
    from fastbee.web.errors import JavaError

    text = data.decode(encoding, "replace")
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("<!DOCTYPE"):
        raise JavaError(
            "DOCTYPE is disallowed when the feature "
            '"http://apache.org/xml/features/disallow-doctype-decl" set to true.',
            "org.xml.sax.SAXException",
        )
    if not stripped:
        return None
    try:
        # the declaration's encoding is the reader's: parse the decoded text
        root = ElementTree.fromstring(_without_declaration(stripped))
    except ElementTree.ParseError as error:
        raise JavaError(f"Error on line {error.position[0]} of document {error.msg} : {error.msg}", "org.dom4j.DocumentException") from error
    return Dom4jElement(root)


def _without_declaration(text: str) -> str:
    if text.startswith("<?xml"):
        end = text.find("?>")
        return text[end + 2 :].lstrip() if end >= 0 else text
    return text
