"""Value objects for paper parsing, mirroring docs/数据结构与接口字段约定.md.

Field names, enum values and null/[] conventions follow the contract verbatim so
that member A can consume them without a translation layer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol

SCHEMA_VERSION = "1.0"

SOURCE_TYPES = ("pdf_upload", "pasted_text", "doi", "url")


class ProcessingStatus(str, Enum):
    """Contract-wide `processing_status` values."""

    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


class ReviewStatus(str, Enum):
    """Contract-wide `review_status` values (docs section 1).

    `confirmed` is reachable only through the user-review entry point: machine
    extraction writes `pending` or `needs_review` and never confirms itself.
    """

    PENDING = "pending"
    NEEDS_REVIEW = "needs_review"
    CONFIRMED = "confirmed"

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


def new_id() -> str:
    return str(uuid.uuid4())


def utc_now() -> str:
    """ISO 8601 UTC, e.g. 2026-11-20T08:30:00Z."""

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ErrorInfo:
    code: str
    message: str
    details: dict[str, Any] | None = None
    retryable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
            "retryable": self.retryable,
        }


@dataclass
class Paper:
    """Contract section 4."""

    id: str
    box_id: str
    schema_version: str = SCHEMA_VERSION
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    abstract: str | None = None
    keywords: list[str] = field(default_factory=list)
    language: str | None = None
    source_type: str = "pdf_upload"
    source_url: str | None = None
    doi: str | None = None
    metadata_review: dict[str, str] = field(default_factory=dict)
    metadata_evidence_ids: dict[str, list[str]] = field(default_factory=dict)
    file_name: str | None = None
    file_size_bytes: int | None = None
    file_ref: str | None = None
    processing_status: str = ProcessingStatus.PROCESSING.value
    warnings: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "title": self.title,
            "authors": list(self.authors),
            "year": self.year,
            "abstract": self.abstract,
            "keywords": list(self.keywords),
            "language": self.language,
            "source_type": self.source_type,
            "source_url": self.source_url,
            "doi": self.doi,
            "metadata_review": dict(self.metadata_review),
            "metadata_evidence_ids": {
                key: list(value) for key, value in self.metadata_evidence_ids.items()
            },
            "file_name": self.file_name,
            "file_size_bytes": self.file_size_bytes,
            "file_ref": self.file_ref,
            "processing_status": self.processing_status,
            "warnings": list(self.warnings),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class EvidenceSpan:
    """Contract section 5."""

    id: str
    box_id: str
    paper_id: str
    text: str
    schema_version: str = SCHEMA_VERSION
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    paragraph_index: int | None = None
    translated_text: str | None = None
    translated_language: str | None = None
    translation_status: str | None = None
    language: str | None = None
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "paper_id": self.paper_id,
            "section": self.section,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "paragraph_index": self.paragraph_index,
            "text": self.text,
            "translated_text": self.translated_text,
            "translated_language": self.translated_language,
            "translation_status": self.translation_status,
            "language": self.language,
            "created_at": self.created_at,
        }


@dataclass
class PageText:
    """Raw text-layer lines of one page, kept for downstream readers.

    Task 3.2 indexes body paragraphs; the front matter a running header or a
    ``Keywords:`` line lives in is furniture for the body and would be lost from
    `EvidenceSpan[]`. Passing the lines through lets metadata extraction reuse
    the same read instead of opening the PDF a second time.
    """

    page_number: int | None
    lines: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"page_number": self.page_number, "lines": list(self.lines)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PageText":
        return cls(page_number=raw.get("page_number"), lines=list(raw.get("lines", [])))


@dataclass
class ParseResult:
    """Outcome of one parse run.

    On failure `paper` and `spans` stay empty: a failure must not be reported as
    an empty success, so callers surface `error` with `processing_status=failed`.
    """

    status: ProcessingStatus
    paper: Paper | None = None
    spans: list[EvidenceSpan] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None
    pages: list[PageText] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    def to_payload(self) -> dict[str, Any]:
        """Paper + EvidenceSpan[] bundle for `GET /api/boxes/{box_id}/papers/{paper_id}`."""

        return {
            "paper": self.paper.to_dict() if self.paper else None,
            "spans": [span.to_dict() for span in self.spans],
        }


class ResponseLike(Protocol):
    """Anything `async_response` can wrap: a parse result or a metadata result."""

    status: ProcessingStatus
    warnings: list[str]
    error: ErrorInfo | None

    @property
    def failed(self) -> bool: ...

    def to_payload(self) -> dict[str, Any]: ...


def async_response(
    result: ResponseLike,
    *,
    request_id: str | None = None,
    data: Any = None,
) -> dict[str, Any]:
    """Contract section 10 "异步任务统一响应"."""

    if data is None and not result.failed:
        data = result.to_payload()
    return {
        "request_id": request_id or new_id(),
        "processing_status": result.status.value,
        "data": data,
        "warnings": list(result.warnings),
        "error": result.error.to_dict() if result.error else None,
    }
