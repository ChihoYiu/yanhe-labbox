"""Metadata value objects for task 3.3, mirroring docs/数据结构与接口字段约定.md.

`FieldFinding` is the per-field answer the UI renders: a value, a `review_status`
from the contract's shared enum, and the `EvidenceSpan` ids that back it up.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from labbox.parsing.models import (
    SCHEMA_VERSION,
    ErrorInfo,
    EvidenceSpan,
    PageText,
    Paper,
    ParseResult,
    ProcessingStatus,
    ReviewStatus,
)

METADATA_FIELDS = (
    "title",
    "authors",
    "year",
    "abstract",
    "keywords",
    "doi",
    "source_url",
)

FIELD_LABELS: dict[str, str] = {
    "title": "标题",
    "authors": "作者",
    "year": "发表年份",
    "abstract": "摘要",
    "keywords": "关键词",
    "doi": "DOI",
    "source_url": "来源链接",
}

# Which `Paper` attribute each metadata field is persisted in.
FIELD_TARGETS: dict[str, str] = {
    "title": "title",
    "authors": "authors",
    "year": "year",
    "abstract": "abstract",
    "keywords": "keywords",
    "doi": "doi",
    "source_url": "source_url",
}

ORIGINS = ("paper_text", "pdf_metadata", "import", "none")


def is_empty_value(value: Any) -> bool:
    return value is None or value == "" or value == []


@dataclass
class FieldFinding:
    """One metadata field as the extractor saw it."""

    field: str
    value: Any = None
    review_status: str = ReviewStatus.NEEDS_REVIEW.value
    evidence_ids: list[str] = field(default_factory=list)
    origin: str = "none"
    note: str | None = None
    # ``(page, line)`` the value was read from; used to build evidence, not sent
    # to the UI (the ids it produces are what the UI follows).
    source_lines: list[tuple[int | None, str]] = field(default_factory=list)

    @property
    def missing(self) -> bool:
        return is_empty_value(self.value)

    @property
    def clean(self) -> bool:
        """Reliably recognised: a value the user only has to glance at or already confirmed."""

        return not self.missing and self.review_status in (
            ReviewStatus.PENDING.value,
            ReviewStatus.CONFIRMED.value,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "label": FIELD_LABELS.get(self.field, self.field),
            "value": list(self.value) if isinstance(self.value, list) else self.value,
            "review_status": self.review_status,
            "evidence_ids": list(self.evidence_ids),
            "origin": self.origin,
            "note": self.note,
        }


@dataclass
class PaperDocument:
    """Everything the extractor may read: contract objects, never the PDF again."""

    paper: Paper
    spans: list[EvidenceSpan] = field(default_factory=list)
    pages: list[PageText] = field(default_factory=list)

    @classmethod
    def from_parse_result(cls, result: ParseResult) -> "PaperDocument":
        if result.paper is None:
            raise ValueError("解析失败的返回值没有 paper 对象，无法提取元信息")
        return cls(paper=result.paper, spans=list(result.spans), pages=list(result.pages))


@dataclass
class MetadataResult:
    """Outcome of one metadata request; duck-types `parsing.models.async_response`."""

    status: ProcessingStatus
    paper: Paper | None = None
    findings: dict[str, FieldFinding] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None
    spans: list[EvidenceSpan] = field(default_factory=list)
    new_span_ids: list[str] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    def field(self, name: str) -> FieldFinding | None:
        return self.findings.get(name)

    @property
    def summary(self) -> dict[str, list[str]]:
        """The three buckets member A's 元信息卡片 switches on."""

        extracted: list[str] = []
        needs_review: list[str] = []
        missing: list[str] = []
        for name in METADATA_FIELDS:
            finding = self.findings.get(name)
            if finding is None or finding.missing:
                missing.append(name)
            elif finding.review_status in (
                ReviewStatus.PENDING.value,
                ReviewStatus.CONFIRMED.value,
            ):
                # `confirmed` 也属于「有值可展示」，不是需要处理的那一档。
                extracted.append(name)
            else:
                needs_review.append(name)
        return {"extracted": extracted, "needs_review": needs_review, "missing": missing}

    def to_report(self) -> dict[str, Any]:
        summary = self.summary
        return {
            "schema_version": SCHEMA_VERSION,
            "paper_id": self.paper.id if self.paper else None,
            "box_id": self.paper.box_id if self.paper else None,
            "processing_status": self.status.value,
            "fields": [
                self.findings[name].to_dict()
                for name in METADATA_FIELDS
                if name in self.findings
            ],
            "extracted": summary["extracted"],
            "needs_review": summary["needs_review"],
            "missing": summary["missing"],
            "new_evidence_ids": list(self.new_span_ids),
            "warnings": list(self.warnings),
        }

    def to_payload(self) -> dict[str, Any]:
        return {
            "paper": self.paper.to_dict() if self.paper else None,
            "metadata": self.to_report(),
            "spans": [span.to_dict() for span in self.spans],
        }
