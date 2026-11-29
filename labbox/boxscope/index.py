"""Box-partitioned material index for task 4.1.

The index stores one partition per `box_id`, so a query reads exactly one
partition and never enumerates another box's records on its way to a filter. Each
record keeps the box of the object it came from plus that object's id, which is
what lets a hit walk back to a paper page, a note paragraph or a dataset.

Records that cannot be tied to a verified parent object are quarantined, not
guessed: nothing here assigns orphaned data to a default box.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from labbox.parsing.models import SCHEMA_VERSION, new_id, utc_now

from .context import normalize_box_id
from .errors import (
    INDEX_BOX_MISMATCH,
    INDEX_RECORD_UNSCOPED,
    BoxScopeError,
    box_context_error,
    message_for_code,
)
from .models import attribute_or_key

SOURCE_TYPES = ("paper", "note", "dataset", "experiment_info")
SOURCE_TYPE_LABELS = {
    "paper": "论文",
    "note": "笔记",
    "dataset": "数据集",
    "experiment_info": "实验信息",
}
MAX_CHUNK_CHARS = 1200

STATUS_OK = "ok"
STATUS_NEEDS_REINDEX = "needs_reindex"


@dataclass
class IndexRecord:
    """One retrieval chunk: content plus the box and source object it came from."""

    box_id: str
    source_type: str
    source_id: str
    text: str
    id: str = field(default_factory=new_id)
    schema_version: str = SCHEMA_VERSION
    source_title: str | None = None
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    paragraph_index: int | None = None
    created_at: str = field(default_factory=utc_now)

    @property
    def paper_id(self) -> str | None:
        return self.source_id if self.source_type == "paper" else None

    @property
    def source_label(self) -> str:
        return SOURCE_TYPE_LABELS.get(self.source_type, self.source_type)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "source_title": self.source_title,
            "section": self.section,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "paragraph_index": self.paragraph_index,
            "text": self.text,
            "created_at": self.created_at,
        }


@dataclass
class QuarantinedRecord:
    """An index record refused because its box scope could not be verified."""

    reason_code: str
    object_type: str
    object_id: str
    record_box_id: str | None = None
    expected_box_id: str | None = None
    record_id: str | None = None

    @property
    def message(self) -> str:
        return message_for_code(self.reason_code)

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason_code": self.reason_code,
            "message": self.message,
            "object_type": self.object_type,
            "object_id": self.object_id,
            "record_id": self.record_id,
            "record_box_id": self.record_box_id,
            "expected_box_id": self.expected_box_id,
        }


@dataclass
class IndexWriteResult:
    """What one index build produced, including the records it refused.

    `rejected` holds isolation failures (no verifiable box), which make the index
    untrustworthy until re-built; `warnings` holds content problems such as an
    empty note, which do not.
    """

    source_type: str
    source_id: str
    box_id: str
    indexed: list[str] = field(default_factory=list)
    rejected: list[QuarantinedRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return STATUS_NEEDS_REINDEX if self.rejected else STATUS_OK

    @property
    def object_label(self) -> str:
        return SOURCE_TYPE_LABELS.get(self.source_type, self.source_type)

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "indexed_count": len(self.indexed),
            "rejected_count": len(self.rejected),
            "status": self.status,
            "warnings": list(self.warnings),
            "rejected": [item.to_dict() for item in self.rejected],
        }


class BoxIndex:
    """Retrieval records grouped by box, fed only from verified parent objects."""

    def __init__(self) -> None:
        self._partitions: dict[str, dict[str, IndexRecord]] = {}
        self._quarantine: list[QuarantinedRecord] = []

    # --- writes: the parent object owns the box ------------------------------

    def add_paper(self, paper: Any, spans: Iterable[Any] | None = None) -> IndexWriteResult:
        """Index one parsed paper; `box_id` always comes from the `Paper` object."""

        box_id = self._parent_box(paper, "paper")
        result = IndexWriteResult("paper", str(attribute_or_key(paper, "id", "")), box_id)
        if not box_id:
            return result
        title = attribute_or_key(paper, "title")
        for span in spans if spans is not None else []:
            record_box = normalize_box_id(attribute_or_key(span, "box_id"))
            record_id = str(attribute_or_key(span, "id", ""))
            if not record_box or record_box != box_id:
                self._quarantine.append(
                    QuarantinedRecord(
                        reason_code=INDEX_RECORD_UNSCOPED
                        if not record_box
                        else INDEX_BOX_MISMATCH,
                        object_type="evidence_span",
                        object_id=record_id,
                        record_box_id=record_box or None,
                        expected_box_id=box_id,
                        record_id=record_id,
                    )
                )
                result.rejected.append(self._quarantine[-1])
                continue
            self._append(
                IndexRecord(
                    id=record_id or new_id(),
                    box_id=box_id,
                    source_type="paper",
                    source_id=result.source_id,
                    text=str(attribute_or_key(span, "text", "")),
                    source_title=title,
                    section=attribute_or_key(span, "section"),
                    page_start=attribute_or_key(span, "page_start"),
                    page_end=attribute_or_key(span, "page_end"),
                    paragraph_index=attribute_or_key(span, "paragraph_index"),
                    created_at=str(attribute_or_key(span, "created_at", utc_now())),
                )
            )
            result.indexed.append(record_id)
        if not spans:
            self._warn(result, "论文没有任何可索引的正文片段")
        return result

    def add_note(self, note: Any) -> IndexWriteResult:
        box_id = self._parent_box(note, "note")
        result = IndexWriteResult("note", str(attribute_or_key(note, "id", "")), box_id)
        if not box_id:
            return result
        content = str(attribute_or_key(note, "content", "") or "")
        chunks = chunk_text(content)
        if not chunks:
            self._warn(result, "笔记正文为空，没有可索引的片段")
            return result
        title = attribute_or_key(note, "title")
        for paragraph_index, text in chunks:
            record = IndexRecord(
                box_id=box_id,
                source_type="note",
                source_id=result.source_id,
                text=text,
                source_title=title,
                paragraph_index=paragraph_index,
            )
            self._append(record)
            result.indexed.append(record.id)
        return result

    def add_dataset(self, dataset: Any) -> IndexWriteResult:
        box_id = self._parent_box(dataset, "dataset")
        result = IndexWriteResult("dataset", str(attribute_or_key(dataset, "id", "")), box_id)
        if not box_id:
            return result
        record = IndexRecord(
            box_id=box_id,
            source_type="dataset",
            source_id=result.source_id,
            text=describe_dataset(dataset),
            source_title=attribute_or_key(dataset, "name"),
        )
        self._append(record)
        result.indexed.append(record.id)
        return result

    def add_experiment_info(self, info: Any) -> IndexWriteResult:
        box_id = self._parent_box(info, "experiment_info")
        result = IndexWriteResult(
            "experiment_info", str(attribute_or_key(info, "id", "")), box_id
        )
        if not box_id:
            return result
        text = describe_experiment_info(info)
        if not text:
            self._warn(result, "实验信息没有任何可索引的文字")
            return result
        record = IndexRecord(
            box_id=box_id,
            source_type="experiment_info",
            source_id=result.source_id,
            text=text,
            source_title=attribute_or_key(info, "name"),
        )
        self._append(record)
        result.indexed.append(record.id)
        return result

    def remove_source(self, *, box_id: str, source_type: str, source_id: str) -> int:
        """Drop a source's records before re-indexing it into its own box."""

        partition = self._partitions.get(normalize_box_id(box_id), {})
        doomed = [
            record_id
            for record_id, record in partition.items()
            if record.source_type == source_type and record.source_id == source_id
        ]
        for record_id in doomed:
            del partition[record_id]
        if not partition:
            self._partitions.pop(normalize_box_id(box_id), None)
        return len(doomed)

    # --- reads: one partition per query -------------------------------------

    def records(self, box_id: str) -> list[IndexRecord]:
        """Every record of one box. Other partitions are not touched."""

        cleaned = normalize_box_id(box_id)
        if not cleaned:
            raise box_context_error(box_id)
        return list(self._partitions.get(cleaned, {}).values())

    def find(self, box_id: str, record_id: str) -> IndexRecord | None:
        return self._partitions.get(normalize_box_id(box_id), {}).get(record_id)

    def sources(self, box_id: str, source_type: str | None = None) -> list[tuple[str, str]]:
        seen: dict[tuple[str, str], None] = {}
        for record in self.records(box_id):
            if source_type is None or record.source_type == source_type:
                seen.setdefault((record.source_type, record.source_id), None)
        return list(seen)

    def boxes(self) -> list[str]:
        return sorted(self._partitions)

    def count(self, box_id: str | None = None) -> int:
        if box_id is None:
            return sum(len(partition) for partition in self._partitions.values())
        return len(self._partitions.get(normalize_box_id(box_id), {}))

    # --- integrity -----------------------------------------------------------

    @property
    def quarantine(self) -> list[QuarantinedRecord]:
        return list(self._quarantine)

    def quarantine_of(self, record_id: str) -> QuarantinedRecord | None:
        for item in self._quarantine:
            if item.record_id == record_id or item.object_id == record_id:
                return item
        return None

    @property
    def needs_reindex(self) -> bool:
        return bool(self._quarantine)

    def status(self) -> dict[str, Any]:
        return {
            "status": STATUS_NEEDS_REINDEX if self._quarantine else STATUS_OK,
            "record_count": self.count(),
            "box_count": len(self._partitions),
            "quarantined_count": len(self._quarantine),
            "quarantined": [item.to_dict() for item in self._quarantine],
        }

    def audit(self) -> dict[str, Any]:
        """Per-box view of what is indexed, used to check every record carries a box.

        A record can only live under a partition key equal to its own `box_id`
        (`_append` refuses otherwise), so `missing_box_id` staying at zero is the
        structural guarantee rather than a hopeful summary.
        """

        per_box: dict[str, Any] = {}
        problems: list[dict[str, Any]] = []
        for box_id, partition in sorted(self._partitions.items()):
            by_type: dict[str, int] = {}
            for record_id, record in partition.items():
                by_type[record.source_type] = by_type.get(record.source_type, 0) + 1
                if normalize_box_id(record.box_id) != box_id or not record.source_id:
                    problems.append({"record_id": record_id, "reason": "box_id 与分区不一致"})
            per_box[box_id] = {
                "records": len(partition),
                "by_source_type": dict(sorted(by_type.items())),
                "missing_box_id": sum(1 for r in partition.values() if not normalize_box_id(r.box_id)),
            }
        return {
            "status": STATUS_NEEDS_REINDEX if (problems or self._quarantine) else STATUS_OK,
            "boxes": per_box,
            "inconsistencies": problems,
            "quarantined": [item.to_dict() for item in self._quarantine],
        }

    # --- persistence ---------------------------------------------------------

    def export(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "index_version": SCHEMA_VERSION,
            "records": [
                record.to_dict()
                for partition in self._partitions.values()
                for record in partition.values()
            ],
        }
        if self._quarantine:
            payload["quarantined"] = [item.to_dict() for item in self._quarantine]
        return payload

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "BoxIndex":
        """Rebuild an index, quarantining whatever has no verifiable box.

        Legacy dumps (task 3.2 era) have no `box_id` on their chunks: those records
        come back as quarantine entries with `INDEX_RECORD_UNSCOPED` and need
        `reindex`, which is exactly the point — they must not be served from a box
        nobody proved they belong to.
        """

        index = cls()
        records = payload.get("records")
        if records is None:
            records = payload.get("chunks", [])
        for raw in records:
            if not isinstance(raw, dict):
                continue
            record_box = normalize_box_id(raw.get("box_id"))
            record_id = str(raw.get("id") or "") or new_id()
            source_type = str(raw.get("source_type") or "")
            source_id = str(raw.get("source_id") or raw.get("paper_id") or "")
            if source_type not in SOURCE_TYPES or not source_id:
                index._quarantine.append(
                    QuarantinedRecord(
                        reason_code=INDEX_RECORD_UNSCOPED,
                        object_type=source_type or "unknown",
                        object_id=record_id,
                        record_box_id=record_box or None,
                        record_id=record_id,
                    )
                )
                continue
            if not record_box:
                index._quarantine.append(
                    QuarantinedRecord(
                        reason_code=INDEX_RECORD_UNSCOPED,
                        object_type=source_type,
                        object_id=source_id,
                        record_box_id=None,
                        expected_box_id=None,
                        record_id=record_id,
                    )
                )
                continue
            index._append(
                IndexRecord(
                    id=record_id,
                    box_id=record_box,
                    source_type=source_type,
                    source_id=source_id,
                    text=str(raw.get("text") or ""),
                    source_title=raw.get("source_title"),
                    section=raw.get("section"),
                    page_start=raw.get("page_start"),
                    page_end=raw.get("page_end"),
                    paragraph_index=raw.get("paragraph_index"),
                    created_at=str(raw.get("created_at") or utc_now()),
                )
            )
        for raw in payload.get("quarantined", []):
            index._quarantine.append(
                QuarantinedRecord(
                    reason_code=str(raw.get("reason_code") or INDEX_RECORD_UNSCOPED),
                    object_type=str(raw.get("object_type") or "unknown"),
                    object_id=str(raw.get("object_id") or ""),
                    record_box_id=raw.get("record_box_id"),
                    expected_box_id=raw.get("expected_box_id"),
                    record_id=raw.get("record_id"),
                )
            )
        return index

    # --- internals -----------------------------------------------------------

    def _parent_box(self, parent: Any, source_type: str) -> str:
        """The parent's `box_id`, or `""` plus a quarantine entry when it has none."""

        box_id = normalize_box_id(attribute_or_key(parent, "box_id"))
        object_id = str(attribute_or_key(parent, "id", ""))
        if not box_id:
            self._quarantine.append(
                QuarantinedRecord(
                    reason_code=INDEX_RECORD_UNSCOPED,
                    object_type=source_type,
                    object_id=object_id,
                    record_box_id=box_id or None,
                )
            )
        return box_id

    def _warn(self, result: IndexWriteResult, note: str) -> None:
        """Nothing to index is a content problem, not an isolation breach."""

        result.warnings.append(note)

    def _append(self, record: IndexRecord) -> None:
        cleaned = normalize_box_id(record.box_id)
        if not cleaned:
            raise BoxScopeError(
                INDEX_RECORD_UNSCOPED,
                details={"record_id": record.id, "source_type": record.source_type},
            )
        if cleaned != record.box_id:
            raise BoxScopeError(
                INDEX_BOX_MISMATCH,
                details={"record_id": record.id, "source_type": record.source_type},
            )
        record.box_id = cleaned
        self._partitions.setdefault(cleaned, {})[record.id] = record


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[tuple[int, str]]:
    """Split free text into ``(paragraph_index, chunk)`` pairs.

    A paragraph over `max_chars` becomes several chunks sharing one
    `paragraph_index`, the convention `EvidenceSpan.paragraph_index` follows.
    """

    out: list[tuple[int, str]] = []
    normalized = str(text or "").replace("\r\n", "\n")
    for index, block in enumerate(normalized.split("\n\n")):
        paragraph = " ".join(line.strip() for line in block.splitlines() if line.strip())
        if not paragraph:
            continue
        out.extend((index, piece) for piece in _wrap(paragraph, max_chars))
    return out
def _wrap(paragraph: str, max_chars: int) -> list[str]:
    if len(paragraph) <= max_chars:
        return [paragraph]
    return [paragraph[i : i + max_chars] for i in range(0, len(paragraph), max_chars)]


def describe_dataset(dataset: Any) -> str:
    """The indexed text for a dataset: its name plus column descriptions."""

    name = attribute_or_key(dataset, "name", "")
    parts = [f"数据集「{name}」"] if name else ["数据集"]
    columns = attribute_or_key(dataset, "columns", []) or []
    described: list[str] = []
    for column in columns:
        column_name = attribute_or_key(column, "name", "")
        if not column_name:
            continue
        unit = attribute_or_key(column, "unit")
        described.append(f"{column_name}（{unit}）" if unit else str(column_name))
    if described:
        parts.append("列：" + "、".join(described))
    row_count = attribute_or_key(dataset, "row_count")
    if row_count is not None:
        parts.append(f"{row_count} 行")
    file_name = attribute_or_key(dataset, "file_name")
    if file_name:
        parts.append(f"文件：{file_name}")
    return "；".join(parts)


def describe_experiment_info(info: Any) -> str:
    name = attribute_or_key(info, "name", "")
    subject = attribute_or_key(info, "research_object")
    chunks: list[str] = []
    for label, key in (
        ("条件", "conditions"),
        ("结果", "results"),
        ("方法", "methods"),
    ):
        values = attribute_or_key(info, key, []) or []
        names = [
            str(attribute_or_key(value, "raw_value") or attribute_or_key(value, "name") or "")
            for value in values
        ]
        names = [item for item in names if item]
        if names:
            chunks.append(f"{label}：" + "、".join(names))
    head = " / ".join([item for item in (str(name) if name else "", str(subject) if subject else "") if item])
    return "；".join([item for item in ([head] if head else []) + chunks if item])
