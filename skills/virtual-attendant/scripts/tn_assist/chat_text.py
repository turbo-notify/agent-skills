"""A model's words as they are typed on WhatsApp (spec 2026-12-03 "resolves", D7).

WhatsApp shows document markup as raw characters, and a dash between clauses reads as written by a
machine. Only unmistakable markup is rewritten; ranges and ordinary hyphens stay.
"""

from __future__ import annotations

import re

_HEADING = re.compile(r"(?m)^#{1,6}[ \t]+")
_BOLD = re.compile(r"(?<![\w*])\*\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*\*(?![\w*])")
_LINK = re.compile(r"\[([^\]\n]{1,200})\]\((https?://[^\s)]{1,500})\)")
# only a long dash between two words: next to a number or a currency it may be a range
_DASH = re.compile(r"(?<=[^\W\d_])[ \t]+\u2014[ \t]+(?=[^\W\d_])")


def _bare(match: re.Match[str]) -> str:
    words, url = match.group(1).strip(), match.group(2)
    return url if words.rstrip("/") == url.rstrip("/") else f"{words}: {url}"


def for_whatsapp(text: str) -> str:
    text = _HEADING.sub("", text)
    text = _BOLD.sub(r"*\1*", text)
    text = _LINK.sub(_bare, text)
    return _DASH.sub(", ", text)
