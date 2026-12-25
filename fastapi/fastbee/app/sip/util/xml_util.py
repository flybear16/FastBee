"""com.fastbee.sip.util.XmlUtil (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/util/XmlUtil.java):
the dom4j helpers the handlers read a message with."""

from __future__ import annotations

from fastbee.app.sip.util.dom4j_element import Dom4jElement, read_xml


def getText(em, tag: str) -> str | None:  # noqa: N802
    """The text of em's child called tag, null without one."""
    if em is None:
        return None
    e = em.element(tag)
    return None if e is None else e.getText()


def listNodes(node, nodeName: str) -> list[dict] | None:  # noqa: N802
    """Every attribute of the nodes called nodeName, below node, one map each (recursively)."""
    if node is None:
        return None
    listMap: list[dict] = []
    attributes = node.attributes()
    found: dict | None = None
    for attribute in attributes:
        if nodeName == node.getName():
            if found is None:
                found = {}
                listMap.append(found)
            found[attribute.getName()] = attribute.getValue()
    for e in node.elementIterator():
        listMap.extend(listNodes(e, nodeName))
    return listMap


def getRootElement(evt) -> Dom4jElement | None:  # noqa: N802
    """The request's content as an element, read as GBK with doctype declarations disallowed."""
    request = evt.getRequest()
    return read_xml(request.getRawContent(), "gbk")


__all__ = ["Dom4jElement", "getText", "getRootElement", "listNodes"]
