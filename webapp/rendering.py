"""Safe Markdown and DaisyUI-friendly rendering for assistant messages."""
from __future__ import annotations

import re

import bleach
import markdown
from django.utils.safestring import mark_safe


_ALLOWED_TAGS = set(bleach.sanitizer.ALLOWED_TAGS) | {
    "p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6",
    "pre", "code", "blockquote", "ul", "ol", "li", "table", "thead",
    "tbody", "tfoot", "tr", "th", "td", "div", "section", "article",
    "span", "small", "sup", "sub", "del", "details", "summary",
    "figure", "figcaption", "kbd", "samp", "progress", "meter",
}
_ALLOWED_PROTOCOLS = {"http", "https", "mailto"}
_CLASS_TOKEN_RE = re.compile(r"^[A-Za-z0-9_:/%.#\-\[\]!]+$")


def _allow_attribute(tag: str, name: str, value: str) -> bool:
    """Allow presentation-only attributes; never allow scripts, event handlers or CSS."""
    if name == "class":
        return all(_CLASS_TOKEN_RE.fullmatch(token) for token in value.split())
    common = {"title", "aria-label", "role"}
    if name in common:
        return True
    if tag == "a" and name == "href":
        return True
    if tag in {"th", "td"} and name in {"colspan", "rowspan", "scope"}:
        return True
    if tag in {"progress", "meter"} and name in {"value", "max", "min", "low", "high", "optimum"}:
        return True
    if tag == "details" and name == "open":
        return True
    if tag == "ol" and name == "start":
        return True
    return False


def render_assistant_markdown(source: str) -> str:
    """Render Markdown (including tables/fenced code) and sanitize the resulting HTML.

    Assistant messages may use a safe subset of DaisyUI markup such as card, alert,
    badge, stats, progress, table, steps and hover-3d. Scripts, styles, forms,
    iframes, event attributes and unsafe URL schemes are removed.
    """
    source = (source or "").strip()
    if not source:
        return ""
    rendered = markdown.markdown(
        source,
        extensions=["extra", "sane_lists", "nl2br"],
        output_format="html5",
    )
    # Give ordinary Markdown tables sensible DaisyUI defaults without requiring
    # the model to emit raw HTML for simple tabular answers.
    rendered = re.sub(
        r"<table(?![^>]*\bclass=)([^>]*)>",
        r'<div class="table-wrap"><table class="table table-zebra table-sm w-full"\1>',
        rendered,
        flags=re.IGNORECASE,
    )
    rendered = re.sub(r"</table>", "</table></div>", rendered, flags=re.IGNORECASE)
    cleaned = bleach.clean(
        rendered,
        tags=_ALLOWED_TAGS,
        attributes=_allow_attribute,
        protocols=_ALLOWED_PROTOCOLS,
        strip=True,
        strip_comments=True,
    )
    return mark_safe(cleaned)
