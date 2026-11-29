"""Materials inside one box: papers, notes, datasets (task 4.1).

Writes take `box_id` from the resolved request scope and never from the payload,
so a body carrying another box's id is refused instead of silently re-labelled.
Reads go through that same scope by partition, which is what makes an
out-of-box `paper_id` / `evidence_id` / `dataset_id` come back as the same
"nothing here" error as an id that never existed.

The four material kinds keep their own store — `PaperStore` (task 3.2),
`NoteStore` (task 4.4), `DatasetStore` (task 4.5) — because re-doing them here
would fork the source of truth. What this class owns is the part none of them
can do alone: stamping the verified box on the way in, and keeping `BoxIndex`
(the retrieval copy) in step with the object store on every write.
"""

from __future__ import annotations

from typing import Any

from labbox.notes.models import Note
from labbox.notes.store import NoteStore
from labbox.parsing.models import EvidenceSpan, Paper
from labbox.parsing.store import PaperStore
from labbox.tasks.datasets import DatasetStore, DatasetTable

from .context import BoxContext, normalize_box_id
from .errors import (
    BOX_ID_CONFLICT,
    INDEX_RECORD_UNSCOPED,
    INDEX_SOURCE_MISSING,
    INDEX_WRITE_DENIED,
    BoxScopeError,
    cross_box_reference,
)
from .index import BoxIndex, IndexWriteResult
from .models import Dataset, attribute_or_key

MATERIAL_TYPES = ("paper", "note", "dataset", "experiment_info")


def stamp_box(context: BoxContext, obj: Any, *, object_type: str) -> str:
    """Force the server-side box onto an object, refusing a conflicting claim.

    A payload that names a box the request does not belong to is a bug or an
    attack, and neither is fixed by re-labelling it: the write is refused and the
    object keeps its original `box_id`.
    """

    object_id = str(attribute_or_key(obj, "id", ""))
    claimed = normalize_box_id(attribute_or_key(obj, "box_id"))
    if claimed and claimed != context.box_id:
        raise BoxScopeError(
            BOX_ID_CONFLICT,
            details={
                "object_id": object_id,
                "object_type": object_type,
                "claimed_box_id": claimed[:80],
            },
        )
    if not context.box_id:
        raise BoxScopeError(
            INDEX_WRITE_DENIED,
            details={"object_id": object_id, "object_type": object_type},
        )
    if isinstance(obj, dict):
        obj["box_id"] = context.box_id
    else:
        try:
            obj.box_id = context.box_id
        except AttributeError as exc:  # pragma: no cover - frozen objects
            raise BoxScopeError(
                INDEX_WRITE_DENIED,
                details={"object_id": object_id, "object_type": object_type},
            ) from exc
    return context.box_id


class BoxMaterial:
    """The papers, notes and datasets of every box, plus their retrieval index."""

    def __init__(
        self,
        *,
        index: BoxIndex | None = None,
        store: PaperStore | None = None,
        note_store: NoteStore | None = None,
        dataset_store: DatasetStore | None = None,
    ) -> None:
        self.index = index if index is not None else BoxIndex()
        self.store = store if store is not None else PaperStore()
        self.note_store = note_store if note_store is not None else NoteStore()
        self.dataset_store = dataset_store if dataset_store is not None else DatasetStore()

    # --- writes --------------------------------------------------------------

    def add_parsed_paper(self, context: BoxContext, result: Any) -> IndexWriteResult:
        """Store a `ParseResult` and index its spans, both under the request's box."""

        paper = getattr(result, "paper", None)
        if paper is None:
            raise BoxScopeError(
                INDEX_SOURCE_MISSING,
                details={"object_type": "paper", "reason": "解析结果没有 paper 对象"},
            )
        stamp_box(context, paper, object_type="paper")
        for span in getattr(result, "spans", []) or []:
            span_box = normalize_box_id(getattr(span, "box_id", None))
            if span_box != context.box_id:
                # The span was cut under another scope; re-labelling it would make
                # the index disagree with the parse that produced it.
                raise BoxScopeError(
                    INDEX_RECORD_UNSCOPED
                    if not span_box
                    else BOX_ID_CONFLICT,
                    details={
                        "object_id": span.id,
                        "object_type": "evidence_span",
                        "paper_id": paper.id,
                        "claimed_box_id": span_box or None,
                    },
                )
        self.store.add(result)
        self.index.remove_source(
            box_id=context.box_id, source_type="paper", source_id=paper.id
        )
        return self.index.add_paper(paper, list(getattr(result, "spans", []) or []))

    def add_note(self, context: BoxContext, note: Any) -> IndexWriteResult:
        if isinstance(note, dict):
            note = Note(**{k: v for k, v in note.items() if k in Note.__dataclass_fields__})
        stamp_box(context, note, object_type="note")
        self.note_store.add(note)
        self.index.remove_source(
            box_id=context.box_id, source_type="note", source_id=note.id
        )
        return self.index.add_note(note)

    def create_note(self, context: BoxContext, *, content: str, title: str | None = None) -> Note:
        """Create a note in the request's box; the box id in the path owns the scope."""

        note = Note(content=content, box_id=context.box_id, title=title)
        self.add_note(context, note)
        return note

    def add_dataset(self, context: BoxContext, dataset: Any, rows: list[dict[str, str]] | None = None) -> IndexWriteResult:
        table = dataset if isinstance(dataset, DatasetTable) else None
        if table is None:
            if isinstance(dataset, dict):
                dataset = Dataset(
                    **{k: v for k, v in dataset.items() if k in Dataset.__dataclass_fields__}
                )
            table = DatasetTable(dataset=dataset, rows=list(rows or []))
        stamp_box(context, table.dataset, object_type="dataset")
        self.dataset_store.add(table)
        self.index.remove_source(
            box_id=context.box_id, source_type="dataset", source_id=table.dataset.id
        )
        return self.index.add_dataset(table.dataset)

    def remove_paper(self, context: BoxContext, paper_id: str) -> int:
        """Drop a paper's index records; the object store keeps the paper itself."""

        return self.index.remove_source(
            box_id=context.box_id, source_type="paper", source_id=paper_id
        )

    # --- reads: scoped by partition, so a foreign id is simply not here ------

    def get_paper(self, context: BoxContext, paper_id: str) -> Paper:
        paper = self.store.paper_in_box(paper_id, context.box_id)
        if paper is None:
            raise cross_box_reference("paper", paper_id)
        return paper

    def get_span(self, context: BoxContext, evidence_id: str) -> EvidenceSpan:
        span = self.store.span_in_box(evidence_id, context.box_id)
        if span is None:
            raise cross_box_reference("evidence_span", evidence_id)
        return span

    def get_note(self, context: BoxContext, note_id: str) -> Note:
        note = self.note_store.get(note_id, context.box_id)
        if note is None:
            raise cross_box_reference("note", note_id)
        return note

    def get_dataset(self, context: BoxContext, dataset_id: str) -> Dataset:
        table = self.dataset_store.get(dataset_id, context.box_id)
        if table is None:
            raise cross_box_reference("dataset", dataset_id)
        return table.dataset

    def get_material(self, context: BoxContext, source_type: str, source_id: str) -> Any:
        reader = {
            "paper": self.get_paper,
            "note": self.get_note,
            "dataset": self.get_dataset,
        }.get(source_type)
        if reader is None:
            raise cross_box_reference(str(source_type), source_id)
        return reader(context, source_id)

    def list_papers(self, context: BoxContext) -> list[Paper]:
        return self.store.papers(context.box_id)

    def list_spans(self, context: BoxContext) -> list[EvidenceSpan]:
        return self.store.spans(context.box_id)

    def list_notes(self, context: BoxContext) -> list[Note]:
        return self.note_store.list(context.box_id)

    def list_datasets(self, context: BoxContext) -> list[Dataset]:
        return self.dataset_store.list(context.box_id)

    # --- reporting -----------------------------------------------------------

    def audit(self, context: BoxContext) -> dict[str, Any]:
        """Per-object `box_id` check for the request's box (acceptance 6).

        Every entry reports `ok` instead of being filtered out, so a record that
        drifted out of the box is visible here rather than silently missing from
        the list.
        """

        return {
            "box_id": context.box_id,
            "papers": [
                self._row(paper.id, paper.box_id, context.box_id, {"paper_id": paper.id})
                for paper in self.store.papers(context.box_id)
            ],
            "evidence_spans": [
                self._row(
                    span.id,
                    span.box_id,
                    context.box_id,
                    {"paper_id": span.paper_id},
                )
                for span in self.store.spans(context.box_id)
            ],
            "notes": [
                self._row(note.id, note.box_id, context.box_id)
                for note in self.note_store.list(context.box_id)
            ],
            "datasets": [
                self._row(dataset.id, dataset.box_id, context.box_id)
                for dataset in self.dataset_store.list(context.box_id)
            ],
            "index_records": [
                self._row(
                    record.id,
                    record.box_id,
                    context.box_id,
                    {"source_type": record.source_type, "source_id": record.source_id},
                )
                for record in self.index.records(context.box_id)
            ],
        }

    @staticmethod
    def _row(object_id: str, box_id: Any, expected: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        row = {"id": object_id, "box_id": box_id, "ok": box_id == expected}
        if extra:
            row.update(extra)
        return row

    def status(self) -> dict[str, Any]:
        report = self.index.status()
        report["papers"] = len(self.store)
        report["notes"] = len(self.note_store)
        report["datasets"] = len(self.dataset_store)
        return report
