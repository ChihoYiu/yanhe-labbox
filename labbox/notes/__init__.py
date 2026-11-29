"""Task 5.x surface for user notes: contract object plus box-scoped store.

    from labbox.notes import Note, NoteStore, new_note, note_paragraphs

    store = NoteStore()
    store.add(new_note(box_id, "预实验：pH 3 时 240 min 去除率 62%，需复做。", title="预实验记录"))

`note_paragraphs` exists for the retrieval layer (task 4.2): a note is matched and
quoted block by block, so a hit can be pointed at "笔记·段落 2" instead of at the
whole note. Nothing in this package generates paper citations — notes are the
user's own text, not paper evidence.
"""

from __future__ import annotations

from .models import NOTE_SOURCES, Note, new_note, note_paragraphs
from .store import NoteStore, NoteStoreError

__all__ = [
    "NOTE_SOURCES",
    "Note",
    "NoteStore",
    "NoteStoreError",
    "new_note",
    "note_paragraphs",
]
