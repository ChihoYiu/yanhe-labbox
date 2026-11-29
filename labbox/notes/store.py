"""Box-scoped home for user notes.

In-memory, like `PaperStore` and `ExperimentStore`, with the same JSON-shaped
`export`/`load` so a real store can replace it one-for-one. The one rule this
module enforces is the isolation rule: every note carries a `box_id`, and a note
belonging to another box reads as absent rather than as a permission error — the
same non-disclosing behaviour task 4.1 chose for cross-box reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from .models import Note, utc_now


class NoteStoreError(ValueError):
    pass


@dataclass
class NoteStore:
    """Notes for one project, addressable by `(note_id, box_id)`."""

    _items: dict[str, Note] = field(default_factory=dict, repr=False)

    def add(self, note: Note) -> str:
        if not (note.box_id or "").strip():
            raise NoteStoreError("笔记缺少 box_id：每条笔记必须属于一个课题盒子")
        if not (note.content or "").strip():
            raise NoteStoreError(f"笔记 {note.id} 没有正文，无法入库")
        self._items[note.id] = note
        return note.id

    def extend(self, notes: Iterable[Note]) -> int:
        return sum(1 for note in notes if self.add(note))

    def get(self, note_id: str, box_id: str) -> Note | None:
        """`None` for a note owned by another box, not for a missing note."""

        item = self._items.get(note_id)
        if item is None or (item.box_id or "").strip() != (box_id or "").strip():
            return None
        return item

    def require(self, note_id: str, box_id: str) -> Note:
        note = self.get(note_id, box_id)
        if note is None:
            raise NoteStoreError(f"盒子 {box_id} 中没有这条笔记：{note_id}")
        return note

    def update(
        self, note_id: str, box_id: str, *, content: str | None = None, title: str | None = None
    ) -> Note:
        note = self.require(note_id, box_id)
        if content is not None:
            if not content.strip():
                raise NoteStoreError("笔记正文不能清空；如需删除请调用 delete")
            note.content = content
        if title is not None:
            note.title = title.strip() or None
        note.updated_at = utc_now()
        return note

    def delete(self, note_id: str, box_id: str) -> bool:
        """True when this box's note was removed; False when nothing matched."""

        note = self.get(note_id, box_id)
        if note is None:
            return False
        del self._items[note_id]
        return True

    def list(self, box_id: str) -> list[Note]:
        return [note for note in self._items.values() if (note.box_id or "").strip() == box_id.strip()]

    def __len__(self) -> int:
        return len(self._items)

    def export(self) -> dict[str, Any]:
        return {"schema_version": "1.0", "notes": [note.to_dict() for note in self._items.values()]}

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "NoteStore":
        store = cls()
        for raw in payload.get("notes", []):
            store.add(Note.from_dict(raw))
        return store


__all__ = ["NoteStore", "NoteStoreError"]
