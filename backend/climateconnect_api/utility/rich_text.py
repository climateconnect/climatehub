"""
Shared rules for rich-text (Tiptap HTML) fields: length limits and emptiness.

Each field has one named limit (text characters without markup, and raw HTML
characters) that the server checks and the frontend editor receives.
"""

import re
from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

_TAG_RE = re.compile(r"<[^>]+>")
# Blocks that carry content without text.
_MEDIA_RE = re.compile(r"<(img|iframe)\b", re.IGNORECASE)


@dataclass(frozen=True)
class RichTextLimit:
    max_text: int
    max_html: int
    # Formatted with %(max)d and %(length)d.
    html_message: str
    text_message: str


PROJECT_DESCRIPTION_LIMIT = RichTextLimit(
    max_text=4000,
    max_html=20000,
    html_message="Description HTML is too long (max %(max)d characters).",
    text_message=(
        "Your description text is too long (max %(max)d characters)."
        " Please shorten it."
    ),
)

ORGANIZATION_ABOUT_LIMIT = RichTextLimit(
    max_text=8000,
    max_html=40000,
    html_message=_(
        "Your About text contains too much formatting (%(length)d of max"
        " %(max)d characters). Please shorten it."
    ),
    text_message=_(
        "Your About text is too long (%(length)d of max %(max)d characters)."
        " Please shorten it."
    ),
)


def rich_text_length(raw):
    """Number of text characters, without markup."""
    return len(_TAG_RE.sub("", raw or ""))


def check_rich_text_length(raw, limit):
    """Return a user-facing error message if *raw* exceeds *limit*, else None."""
    raw = raw or ""
    if len(raw) > limit.max_html:
        return str(limit.html_message) % {"max": limit.max_html, "length": len(raw)}
    length = rich_text_length(raw)
    if length > limit.max_text:
        return str(limit.text_message) % {"max": limit.max_text, "length": length}
    return None


def is_empty_rich_text(html_input):
    """True for an empty editor (e.g. ``<p></p>``) or whitespace only."""
    if not html_input:
        return True
    if _MEDIA_RE.search(html_input):
        return False
    text = _TAG_RE.sub("", html_input).replace("&nbsp;", "").replace("\xa0", "")
    return not text.strip()
