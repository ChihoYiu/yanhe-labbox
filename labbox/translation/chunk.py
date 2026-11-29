"""Chunking: how a paper becomes batches that fit inside a model request.

Two bounds, both configurable:

* `max_unit_chars` - one evidence span is translated as one unit; a longer span
  is cut at sentence boundaries (reusing the parser's sentence splitter) into
  sub-units that are merged again only after every one of them came back.
* `max_batch_chars` / `max_batch_units` - units are packed paragraph-wise, so a
  batch boundary lands between paragraphs. A paragraph larger than a whole batch
  is streamed across consecutive batches instead of being truncated.

Nothing here sends the full paper in one request, and nothing drops text.
"""

from __future__ import annotations

import re

from ..parsing import segment
from .client import SourceUnit
from .models import DEFAULT_SETTINGS, TranslationSettings

# Fallback cut points for a single sentence longer than the unit limit: CJK text
# has no spaces, so full-width punctuation is the next best thing.
_HARD_BOUNDARY_RE = re.compile(r"[，。、；：！？）》】\n]")
_HARD_WINDOW_RATIO = 0.25


def split_unit_text(text: str, limit: int) -> list[str]:
    """Cut one text into pieces of at most `limit` characters.

    Sentence boundaries first (`parsing.segment.split_long_block`); a sentence
    that is still over the limit gets a boundary-preserving hard cut, because
    letting it through would break the batch-size promise to the model.
    """

    cleaned = segment.normalize_space(text)
    if not cleaned:
        return []
    if limit <= 0:
        return [cleaned]
    if len(cleaned) <= limit:
        return [cleaned]

    out: list[str] = []
    for piece in segment.split_long_block(cleaned, limit):
        out.extend(_hard_split(piece, limit))
    return [piece for piece in out if piece]


def _hard_split(piece: str, limit: int) -> list[str]:
    if len(piece) <= limit:
        return [piece]
    out: list[str] = []
    rest = piece
    while len(rest) > limit:
        cut = _boundary_offset(rest, limit)
        out.append(rest[:cut].strip())
        rest = rest[cut:]
    if rest.strip():
        out.append(rest.strip())
    return [item for item in out if item]


def _boundary_offset(text: str, limit: int) -> int:
    window = max(16, int(limit * _HARD_WINDOW_RATIO))
    start = max(0, limit - window)
    for index in range(limit - 1, start - 1, -1):
        if text[index].isspace():
            return index + 1
    for index in range(limit - 1, start - 1, -1):
        if _HARD_BOUNDARY_RE.match(text[index]):
            return index + 1
    return limit


def build_units(
    *,
    evidence_id: str,
    paragraph_index: int | None,
    text: str,
    source_language: str | None = None,
    settings: TranslationSettings = DEFAULT_SETTINGS,
) -> list[SourceUnit]:
    """Sub-units for one evidence span. `unit_id` is internal to this request."""

    pieces = split_unit_text(text, settings.max_unit_chars)
    return [
        SourceUnit(
            unit_id=f"{evidence_id}#{index}",
            evidence_id=evidence_id,
            paragraph_index=paragraph_index,
            text=piece,
            source_language=source_language,
        )
        for index, piece in enumerate(pieces)
    ]


def pack_batches(
    groups: list[list[SourceUnit]],
    settings: TranslationSettings = DEFAULT_SETTINGS,
) -> list[list[SourceUnit]]:
    """Pack per-span unit groups into batches, keeping paragraphs whole.

    Returns every unit exactly once, in input order: total coverage, no
    truncation, and a batch never sits empty.
    """

    batches: list[list[SourceUnit]] = []
    current: list[SourceUnit] = []
    current_chars = 0

    def flush() -> None:
        nonlocal current, current_chars
        if current:
            batches.append(current)
            current = []
            current_chars = 0

    for group in groups:
        if not group:
            continue
        group_chars = sum(len(unit.text) for unit in group)
        whole = group_chars <= settings.max_batch_chars and len(group) <= settings.max_batch_units
        if whole:
            if current and (
                current_chars + group_chars > settings.max_batch_chars
                or len(current) + len(group) > settings.max_batch_units
            ):
                flush()
            current.extend(group)
            current_chars += group_chars
            continue
        # Oversized paragraph: start a clean batch so its units are not mixed
        # with the next paragraph, then stream it within the limits.
        flush()
        for unit in group:
            if current and (
                current_chars + len(unit.text) > settings.max_batch_chars
                or len(current) >= settings.max_batch_units
            ):
                flush()
            current.append(unit)
            current_chars += len(unit.text)
    flush()
    return batches


def merge_sub_translations(pieces: list[str]) -> str:
    """Rejoin sub-unit translations in order.

    `parsing.segment.join_lines` keeps the spacing rule: no space between two
    CJK characters, one space otherwise.
    """

    return segment.join_lines([piece for piece in pieces if piece])
