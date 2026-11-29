"""User notes inside one project box (contract section 5A).

Notes are the third kind of material a question can be answered from: what the
researcher wrote down themselves, beside the paper fragments (section 5) and the
experiment cards (section 6). They are **not** paper evidence — a note has no
page in a paper to click through to, so a note hit cites `note_id` plus its own
paragraph position and never appears in `citations`.

`Note` mirrors task 4.1's box-scope stub with the same field names, so a
`labbox.boxscope.models.Note` and a `labbox.notes.models.Note` read identically
from the retrieval side; which module the team keeps as the single definition is
registered in the contract's change log (section 13).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from typing import Any

from labbox.parsing.models import SCHEMA_VERSION, new_id, utc_now

NOTE_SOURCES = ("manual", "pasted", "imported")

# A note paragraph is a blank-line separated block, the same convention
# `parse_pasted_text` uses for `paragraph_index`, so the two views can print the
# same "段落 3" label for the same block.
_BLANK_LINE_RE = re.compile(r"\n\s*\n")


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    """Drop keys this version does not know instead of failing on a newer index."""

    known = {f.name for f in fields(Note)}
    return {key: value for key, value in data.items() if key in known}


@dataclass
class Note:
    """Contract section 5A."""

    content: str
    box_id: str
    id: str = field(default_factory=new_id)
    schema_version: str = SCHEMA_VERSION
    title: str | None = None
    source: str = "manual"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.source not in NOTE_SOURCES:
            raise ValueError(f"未知的 Note.source：{self.source!r}")

    def touch(self) -> None:
        self.updated_at = utc_now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "title": self.title,
            "content": self.content,
            "source": self.source,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Note":
        return cls(**_clean(dict(raw)))


def new_note(box_id: str, content: str, *, title: str | None = None, source: str = "manual") -> Note:
    """Blank note with generated id and timestamps, for manual entry in the UI."""

    return Note(content=content, box_id=box_id, title=title, source=source)


def note_paragraphs(content: str) -> list[str]:
    """The note's own blocks, in document order; the list index is the paragraph number.

    A block is separated from the next by one or more blank lines and is returned
    as written (internal line breaks kept). Retrieval quotes these strings, so
    nothing here may rewrite, reorder or merge them.
    """

    if not content:
        return []
    return [block.strip() for block in _BLANK_LINE_RE.split(content) if block.strip()]


__all__ = ["NOTE_SOURCES", "Note", "new_note", "note_paragraphs"]
