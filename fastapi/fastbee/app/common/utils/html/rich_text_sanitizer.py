"""com.fastbee.common.utils.html.RichTextSanitizer: the whitelist of the rich text the backend stores.

The policy is the one the Java class builds with ``HtmlPolicyBuilder``: the inline and block
elements Quill needs, ``<a>`` with an ``http``/``https`` ``href`` and a ``rel="nofollow"``, ``<img>``
with its size, the Quill ``class`` names, and a ``style`` attribute filtered by the default CSS
schema.  The sanitizer under it is the port of the OWASP sanitizer in ``fastbee/owasp/``.
"""

from __future__ import annotations

from fastbee.owasp import css_schema
from fastbee.owasp._java import unicode
from fastbee.owasp.html_sanitizer import NESTING_LIMIT
from fastbee.owasp.html_sanitizer import sanitize as run
from fastbee.owasp.html_stream_renderer import HtmlStreamRenderer
from fastbee.owasp.html_text_escaping_mode import is_void_element
from fastbee.owasp.policies import (
    ElementAndAttributePolicies,
    ElementAndAttributePolicyBasedSanitizerPolicy,
    FilterUrlByProtocolAttributePolicy,
    Identity,
    IdentityElement,
    Matching,
    RelsOnLinksPolicy,
    StylingPolicy,
)
from fastbee.owasp.tag_balancing import TagBalancingHtmlStreamEventReceiver

IMAGE_DIMENSION_PATTERN = r"[0-9]{1,5}"
LINK_TARGET_PATTERN = r"(?i)_(?:blank|self)"

# The safe style classes of Quill's output; an arbitrary class must not widen the front end's styling
QUIL_CLASS_PATTERN = (
    r"(?i)(?:ql-(?:align-(?:center|right|justify)|indent-[1-8]|size-(?:small|large|huge)|"
    r"direction-rtl|font-(?:serif|monospace)|syntax))"
    r"(?:\s+ql-(?:align-(?:center|right|justify)|indent-[1-8]|size-(?:small|large|huge)|"
    r"direction-rtl|font-(?:serif|monospace)|syntax))*"
)

_INLINE_FORMATTING = "b i font s u o sup sub ins del strong strike tt code big small br span em".split()
_BLOCK = "p div h1 h2 h3 h4 h5 h6 ul ol li blockquote".split()
# allowElements("a", "img", "br", "pre", "div", "span"): br, div and span are already in the lists


def _policy() -> tuple[dict[str, ElementAndAttributePolicies], frozenset[str]]:
    url = FilterUrlByProtocolAttributePolicy({"http", "https"})
    # HtmlPolicyBuilder.styleUrlPolicy is REJECT_ALL by default and FastBee never sets it,
    # so no address inside a url() survives the filter
    styling = StylingPolicy(css_schema.default(), lambda address: None)
    quill_class = Matching(QUIL_CLASS_PATTERN)
    size = Matching(IMAGE_DIMENSION_PATTERN)
    elements: dict[str, ElementAndAttributePolicies] = {}

    def allow(*names: str, attrs: dict | None = None, skip: bool = False, el=IdentityElement()) -> None:
        for name in names:
            elements[name] = ElementAndAttributePolicies(name, el, dict(attrs or {"style": styling}), skip)

    allow(
        "a",
        attrs={"href": url, "style": styling, "target": Matching(LINK_TARGET_PATTERN)},
        el=RelsOnLinksPolicy(["nofollow"]),
    )
    allow(
        "img",
        attrs={"alt": Identity(), "height": size, "width": size, "src": url, "style": styling},
        skip=True,
    )
    allow("font", skip=True)
    allow("br")
    allow("div", "li", "ol", "p", "pre", "ul", "span", attrs={"class": quill_class, "style": styling})
    allow(*[name for name in _INLINE_FORMATTING + _BLOCK if name not in elements])
    # allowTextIn is called for every element with text, an image and a break have none
    text_containers = frozenset(name for name in elements if not is_void_element(name)) - {"img", "br"}
    return elements, text_containers


ELEMENTS, TEXT_CONTAINERS = _policy()


def sanitize(html: str | None) -> str | None:
    """The rich text without scripts, event attributes, dangerous protocols and elements that are
    not allowed; ``None`` and the empty string as they are."""
    if html is None or html == "":
        return html
    out: list[str] = []
    renderer = HtmlStreamRenderer(out)
    policy = ElementAndAttributePolicyBasedSanitizerPolicy(renderer, ELEMENTS, TEXT_CONTAINERS)
    balancer = TagBalancingHtmlStreamEventReceiver(policy)
    balancer.set_nesting_limit(NESTING_LIMIT)
    run(html, balancer)
    return unicode("".join(out))
