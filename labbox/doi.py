"""DOI recognition shared by parsing (task 3.2) and metadata extraction (task 3.3).

Kept in one place so the parser and the metadata rules can never disagree about
what counts as a DOI, or normalise the same string differently.
"""

from __future__ import annotations

import re

DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>,;)\]]+", re.IGNORECASE)
_RESOLVER_PREFIX_RE = re.compile(
    r"^(?:doi\s*[:：]\s*|https?://(?:dx\.)?doi\.org/|doi\.org/)", re.IGNORECASE
)
_TRAILING_RE = re.compile(r"[.,;:：！!?\]\)＞>」”]+$")


def extract_doi(text: str | None) -> str | None:
    """First DOI written in `text`, normalised; None when the text says none."""

    if not text:
        return None
    match = DOI_RE.search(text)
    if not match:
        return None
    return normalize_doi(match.group(0))


def normalize_doi(value: str | None) -> str | None:
    """Canonical form of a DOI: resolver prefix and trailing punctuation removed.

    Case is preserved on purpose: rewriting a publisher suffix would change the
    identifier the user copies back into a citation.
    """

    if not value:
        return None
    text = value.strip().strip("<>\"'“”‘’「」『』 ")
    text = _RESOLVER_PREFIX_RE.sub("", text)
    match = DOI_RE.search(text)
    if match:
        text = match.group(0)
    text = _TRAILING_RE.sub("", text)
    return text or None


def same_doi(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return normalize_doi(left) == normalize_doi(right)
