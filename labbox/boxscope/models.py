"""Box-scoped value objects for task 4.1.

`ProjectBox` mirrors docs/数据结构与接口字段约定.md section 3. `Note` is new in
this task (the contract had no note object) and `Dataset` mirrors section 7; both
carry only the fields needed to keep a material record inside one box — CSV
reading and note editing belong to their own tasks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from labbox.notes.models import Note as _Note
from labbox.parsing.models import SCHEMA_VERSION, ProcessingStatus, new_id, utc_now

NOTE_SOURCES = ("manual", "pasted", "imported")
DATASET_FORMATS = ("csv",)


def attribute_or_key(obj: Any, name: str, default: Any = None) -> Any:
    """Read a field from a dataclass or a plain dict alike.

    The index accepts either: HTTP handlers hand over parsed JSON, the parser
    hands over objects.
    """

    if obj is None:
        return default
    if isinstance(obj, dict):
        value = obj.get(name, default)
    else:
        value = getattr(obj, name, default)
    return default if value is None else value


@dataclass
class ProjectBox:
    """Contract section 3."""

    name: str
    id: str = field(default_factory=new_id)
    schema_version: str = SCHEMA_VERSION
    description: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def touch(self) -> None:
        self.updated_at = utc_now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "name": self.name,
            "description": self.description,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


# Contract section 5A. Task 4.1 fixed the field list; `labbox.notes.models` owns
# the class (it also has the paragraph helpers and `from_dict`). One definition,
# so a note written through either module is the same object to `NoteStore` and to
# retrieval — the alias is registered in the contract change log.
Note = _Note


@dataclass
class Dataset:
    """Contract section 7, box-scoped stub.

    `columns` / `preview_rows` / `summary` are filled by the CSV importer (task
    5.2); the fields that matter for isolation (`box_id`, `data_ref`) are always
    set. `summary` stays optional so pre-5.2 records load unchanged.
    """

    name: str
    box_id: str
    file_name: str
    id: str = field(default_factory=new_id)
    schema_version: str = SCHEMA_VERSION
    file_size_bytes: int = 0
    format: str = "csv"
    encoding: str | None = None
    delimiter: str | None = ","
    row_count: int | None = None
    column_count: int | None = None
    columns: list[dict[str, Any]] = field(default_factory=list)
    preview_rows: list[dict[str, Any]] = field(default_factory=list)
    data_ref: str | None = None
    processing_status: str = ProcessingStatus.QUEUED.value
    warnings: list[str] = field(default_factory=list)
    # Optional so a dataset saved before task 5.2 loads unchanged; new imports fill
    # row/column counts, missing-cell totals and the missing-value rule here.
    summary: dict[str, Any] | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "name": self.name,
            "file_name": self.file_name,
            "file_size_bytes": self.file_size_bytes,
            "format": self.format,
            "encoding": self.encoding,
            "delimiter": self.delimiter,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "columns": [dict(column) for column in self.columns],
            "preview_rows": [dict(row) for row in self.preview_rows],
            "data_ref": self.data_ref,
            "processing_status": self.processing_status,
            "warnings": list(self.warnings),
            "summary": dict(self.summary) if self.summary is not None else None,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
