"""Where `QARecord`s live between requests (in-memory, box-scoped).

Like `PaperStore`, this is deliberately not a database: the project has none yet.
What it does guarantee is the isolation rule the UI depends on — a record read with
the wrong `box_id` is refused as if it did not exist, so a stale link from one box
cannot render another box's answer or citations.
"""

from __future__ import annotations

from typing import Any, Iterable

from labbox.boxscope.errors import cross_box_reference

from .models import QARecord


class QAStore:
    """Saved answers, addressable only through their own box."""

    def __init__(self, records: Iterable[QARecord] = ()) -> None:
        self._items: dict[str, QARecord] = {record.id: record for record in records}

    def add(self, record: QARecord) -> str:
        if not record.box_id:
            raise ValueError("问答记录必须带 box_id")
        self._items[record.id] = record
        return record.id

    def get(self, record_id: str, *, box_id: str) -> QARecord | None:
        """Another box's record reads as absent, never as a foreign object."""

        record = self._items.get(record_id)
        if record is None or record.box_id != box_id:
            return None
        return record

    def require(self, record_id: str, *, box_id: str) -> QARecord:
        record = self.get(record_id, box_id=box_id)
        if record is None:
            raise cross_box_reference("qa_record", record_id)
        return record

    def for_box(self, box_id: str) -> list[QARecord]:
        return [record for record in self._items.values() if record.box_id == box_id]

    def __len__(self) -> int:
        return len(self._items)

    def export(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "records": [record.to_dict() for record in self._items.values()],
        }

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "QAStore":
        store = cls()
        for raw in payload.get("records", []):
            record = QARecord.from_dict(raw)
            if record.box_id:
                store.add(record)
        return store
