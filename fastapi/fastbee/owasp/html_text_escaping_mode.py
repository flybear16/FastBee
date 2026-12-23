"""org.owasp.html.HtmlTextEscapingMode: which elements take their content literally and which are void."""

from __future__ import annotations

from enum import Enum


class HtmlTextEscapingMode(Enum):
    PCDATA = 1
    CDATA = 2
    CDATA_SOMETIMES = 3
    RCDATA = 4
    PLAIN_TEXT = 5
    VOID = 6


# ESCAPING_MODES: the canonical tag name and its mode
ESCAPING_MODES = {
    "iframe": HtmlTextEscapingMode.CDATA,
    "listing": HtmlTextEscapingMode.CDATA_SOMETIMES,
    "xmp": HtmlTextEscapingMode.CDATA,
    "comment": HtmlTextEscapingMode.CDATA_SOMETIMES,  # IE only
    "plaintext": HtmlTextEscapingMode.PLAIN_TEXT,
    "script": HtmlTextEscapingMode.CDATA,
    "style": HtmlTextEscapingMode.CDATA,
    "textarea": HtmlTextEscapingMode.RCDATA,
    "title": HtmlTextEscapingMode.RCDATA,
    "area": HtmlTextEscapingMode.VOID,
    "base": HtmlTextEscapingMode.VOID,
    "br": HtmlTextEscapingMode.VOID,
    "col": HtmlTextEscapingMode.VOID,
    "command": HtmlTextEscapingMode.VOID,
    "embed": HtmlTextEscapingMode.VOID,
    "hr": HtmlTextEscapingMode.VOID,
    "img": HtmlTextEscapingMode.VOID,
    "input": HtmlTextEscapingMode.VOID,
    "keygen": HtmlTextEscapingMode.VOID,
    "link": HtmlTextEscapingMode.VOID,
    "meta": HtmlTextEscapingMode.VOID,
    "param": HtmlTextEscapingMode.VOID,
    "source": HtmlTextEscapingMode.VOID,
    "track": HtmlTextEscapingMode.VOID,
    "wbr": HtmlTextEscapingMode.VOID,
    "basefont": HtmlTextEscapingMode.VOID,
    "isindex": HtmlTextEscapingMode.VOID,
}


def get_mode_for_tag(canon_tag_name: str) -> HtmlTextEscapingMode:
    return ESCAPING_MODES.get(canon_tag_name, HtmlTextEscapingMode.PCDATA)


def is_tag_followed_by_literal_content(canon_tag_name: str) -> bool:
    mode = get_mode_for_tag(canon_tag_name)
    return mode not in (HtmlTextEscapingMode.PCDATA, HtmlTextEscapingMode.VOID)


def is_void_element(canon_tag_name: str) -> bool:
    return get_mode_for_tag(canon_tag_name) == HtmlTextEscapingMode.VOID
