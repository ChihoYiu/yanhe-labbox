"""Translation task objects, mirroring docs/数据结构与接口字段约定.md.

`TranslationTask` is the stable result member A polls: one entry per evidence
span (`evidence_id` + `paragraph_index` + target language + status), aggregate
`progress`, and per-segment `error` with `retryable`. It never claims success
for a span whose translation is missing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..parsing.models import (
    SCHEMA_VERSION,
    ErrorInfo,
    ProcessingStatus,
    new_id,
    utc_now,
)
from .errors import as_error_info

TERMINAL_STATUSES = frozenset(
    {
        ProcessingStatus.COMPLETED.value,
        ProcessingStatus.PARTIAL.value,
        ProcessingStatus.FAILED.value,
    }
)


@dataclass
class TranslationSettings:
    """Tunable bounds so no caller has to patch the module for limits."""

    max_unit_chars: int = 800
    max_batch_chars: int = 4000
    max_batch_units: int = 32
    min_output_ratio: float = 0.12
    max_output_ratio: float = 6.0
    language_guard: bool = True
    # Only the codes the project's language detection can produce today.
    supported_target_languages: tuple[str, ...] = ("zh", "en")
    # Below this many characters the length-ratio guard is not applied: short,
    # symbol-heavy paragraphs legitimately change size a lot.
    ratio_guard_min_chars: int = 40


DEFAULT_SETTINGS = TranslationSettings()


@dataclass
class TranslationSegment:
    """Per-evidence-span result, the row the reading UI renders."""

    evidence_id: str
    paragraph_index: int | None
    target_language: str
    translated_text: str | None = None
    processing_status: str = ProcessingStatus.QUEUED.value
    source_language: str | None = None
    unit_count: int = 1
    from_existing: bool = False
    error: ErrorInfo | None = None

    @property
    def succeeded(self) -> bool:
        return self.processing_status == ProcessingStatus.COMPLETED.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "paragraph_index": self.paragraph_index,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "translated_text": self.translated_text,
            "processing_status": self.processing_status,
            "unit_count": self.unit_count,
            "from_existing": self.from_existing,
            "error": self.error.to_dict() if self.error else None,
        }


@dataclass
class TranslationTask:
    """One translate/retry run over one paper."""

    box_id: str
    paper_id: str
    target_language: str
    id: str = field(default_factory=new_id)
    schema_version: str = SCHEMA_VERSION
    source_language: str | None = None
    processing_status: str = ProcessingStatus.QUEUED.value
    segments: list[TranslationSegment] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None
    client_kind: str = "unknown"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    completed_at: str | None = None

    @property
    def status(self) -> ProcessingStatus:
        return ProcessingStatus(self.processing_status)

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    @property
    def progress(self) -> dict[str, int]:
        """Counts the UI needs for a progress bar; keys are stable."""

        counts = {"requested": 0, "completed": 0, "failed": 0, "pending": 0}
        for segment in self.segments:
            counts["requested"] += 1
            status = segment.processing_status
            if status == ProcessingStatus.COMPLETED.value:
                counts["completed"] += 1
            elif status == ProcessingStatus.FAILED.value:
                counts["failed"] += 1
            else:
                counts["pending"] += 1
        counts["skipped_existing"] = sum(1 for seg in self.segments if seg.from_existing)
        return counts

    @property
    def retryable(self) -> bool:
        """Any failed segment, or a retryable task-level error, means retry helps."""

        if any(segment.error and segment.error.retryable for segment in self.segments):
            return True
        return bool(self.error and self.error.retryable)

    def segment(self, evidence_id: str) -> TranslationSegment | None:
        for item in self.segments:
            if item.evidence_id == evidence_id:
                return item
        return None

    def touch(self) -> None:
        self.updated_at = utc_now()
        if self.status in (
            ProcessingStatus.COMPLETED,
            ProcessingStatus.PARTIAL,
            ProcessingStatus.FAILED,
        ):
            self.completed_at = self.updated_at

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "paper_id": self.paper_id,
            "target_language": self.target_language,
            "source_language": self.source_language,
            "processing_status": self.processing_status,
            "client_kind": self.client_kind,
            "progress": dict(self.progress),
            "segments": [segment.to_dict() for segment in self.segments],
            "warnings": list(self.warnings),
            "error": self.error.to_dict() if self.error else None,
            "retryable": self.retryable,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "completed_at": self.completed_at,
        }

    def to_payload(self) -> dict[str, Any]:
        """`data` for the contract section 10 envelope."""

        return {"translation_task": self.to_dict()}


def task_from_dict(raw: dict[str, Any]) -> TranslationTask:
    """Rebuild a task from a saved payload so a retry can span CLI runs."""

    task = TranslationTask(
        box_id=raw.get("box_id", ""),
        paper_id=raw.get("paper_id", ""),
        target_language=raw.get("target_language", ""),
    )
    for key, value in raw.items():
        if key in ("segments", "error", "progress"):
            continue
        if key in TranslationTask.__dataclass_fields__:
            setattr(task, key, value)
    task.segments = [_segment_from_dict(item) for item in raw.get("segments", [])]
    task.error = _error_from_dict(raw.get("error"))
    return task


def _segment_from_dict(raw: dict[str, Any]) -> TranslationSegment:
    known = {
        key: value
        for key, value in raw.items()
        if key in TranslationSegment.__dataclass_fields__ and key != "error"
    }
    return TranslationSegment(**known, error=_error_from_dict(raw.get("error")))


def _error_from_dict(raw: Any) -> ErrorInfo | None:
    if not raw:
        return None
    try:
        return ErrorInfo(
            code=raw["code"],
            message=raw.get("message") or "翻译失败，请稍后重试。",
            details=raw.get("details"),
            retryable=bool(raw.get("retryable", False)),
        )
    except KeyError:
        return as_error_info(ValueError("error 字段不完整"))


def translation_response(
    task: TranslationTask,
    *,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Contract section 10 envelope for a translation task.

    `failed` keeps `data` when there are segments to retry, because per-segment
    errors are the retry entry point; a rejected request has no segments, so
    `data` is null exactly like the parser's failures.
    """

    has_results = task.status.value in (
        ProcessingStatus.COMPLETED.value,
        ProcessingStatus.PARTIAL.value,
    )
    include_data = has_results or task.status.value in (
        ProcessingStatus.QUEUED.value,
        ProcessingStatus.PROCESSING.value,
    ) or bool(task.segments)
    return {
        "request_id": request_id or new_id(),
        "processing_status": task.processing_status,
        "data": task.to_payload() if include_data else None,
        "warnings": list(task.warnings),
        "error": task.error.to_dict() if task.error else None,
    }
