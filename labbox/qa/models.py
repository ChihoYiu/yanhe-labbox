"""Value objects for grounded box Q&A, mirroring contract sections 8 and 10.

Field names, enum values and the null-vs-``[]`` rules come straight from
``docs/数据结构与接口字段约定.md``; the additions this task makes are all optional
and backward compatible, and are registered in section 13 of that document:

* :class:`SourceRef` — a ``Citation`` can now point at a box material that is not a
  paper span (a user note) and still be walk-back-able. The paper fields keep their
  old meaning: for a note citation ``paper_id`` is ``null`` because there is no
  paper, and ``evidence_id`` carries the note id so existing UI keys stay populated.
* :class:`AnswerClaim` — the answer is a list of typed claims, which is what lets
  the UI tell 论文事实 / 综合归纳 / 建议 apart instead of grepping the prose, plus
  ``box_record`` for a sentence whose only evidence is box material that is not a
  paper (section 5A: a note is not paper evidence).
* :class:`ConflictReport` and :class:`VerificationReport` — what was refused, and
  why, so a citation list can be audited rather than trusted.

Task 4.5 (任务模式与路由) reuses these objects as the citation and claim layer for all
five task types and adds, also optional and also registered in section 13:
``task_plan`` in `ANSWER_TYPES`, ``computed_result`` in `CLAIM_KINDS`, and the
task-linkage fields on :class:`QARecord` listed in its docstring.

``relevance`` is the retrieval score and nothing more: it never means "confidence
that this statement is true", and :attr:`VerificationReport` says so in the payload.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

from labbox.parsing.models import (
    SCHEMA_VERSION,
    ErrorInfo,
    ProcessingStatus,
    new_id,
    utc_now,
)
from labbox.retrieval.config import SOURCE_EXPERIMENT as SOURCE_EXPERIMENT_CARD
from labbox.retrieval.config import SOURCE_NOTE as SOURCE_NOTE_KIND
from labbox.retrieval.config import SOURCE_PAPER

# Contract section 8 `answer_type`, plus `task_plan` (task 4.5): the parent record of
# a mixed request is a plan, not any single answer type, and its sub-records keep
# their own types below it.
ANSWER_TYPES = (
    "box_qa",
    "translation",
    "paper_summary",
    "experiment_extraction",
    "paper_comparison",
    "data_question",
    "task_plan",
)

# The kinds a sentence in an answer may be. `computed_result` was added by task 4.5
# for numbers that came out of the analysis code over the user's own dataset: they are
# not paper facts and must not be styled as one, and the grounding gate in
# `verify.py` never sees them — a computed value is checked against the dataset, not
# against a quote.
#
# `box_record` is 4.3's own addition for the same reason: section 5A of the contract
# says a note is *not* paper evidence, so a sentence whose only citation is a note
# cannot wear the 论文事实 label either. It is still box material with a walk-back —
# it just says "what you recorded here", not "what the paper reports".
KIND_PAPER_FACT = "paper_fact"
KIND_SYNTHESIS = "synthesis"
KIND_SUGGESTION = "suggestion"
KIND_BOX_RECORD = "box_record"
KIND_COMPUTED_RESULT = "computed_result"
KIND_WEB_FACT = "web_fact"
CLAIM_KINDS = (
    KIND_PAPER_FACT,
    KIND_SYNTHESIS,
    KIND_SUGGESTION,
    KIND_BOX_RECORD,
    KIND_COMPUTED_RESULT,
    KIND_WEB_FACT,
)

CLAIM_KIND_LABELS = {
    KIND_PAPER_FACT: "论文事实",
    KIND_SYNTHESIS: "综合归纳",
    KIND_SUGGESTION: "建议",
    KIND_BOX_RECORD: "盒内记录（来自笔记等自有资料，非论文结论）",
    KIND_COMPUTED_RESULT: "计算结果（来自盒内数据，非论文结论）",
    KIND_WEB_FACT: "网络检索（公开网页摘要，非盒内论文证据）",
}

# `SourceRef.source_type` vocabulary, taken from task 4.2 rather than restated: a
# citation names the same source kinds the retrieval result reports. `paper_span`
# is the only one that fills `Citation.paper_id`; the others answer through
# `source_ref` alone.
SOURCE_PAPER_SPAN = SOURCE_PAPER
SOURCE_EXPERIMENT = SOURCE_EXPERIMENT_CARD
SOURCE_NOTE = SOURCE_NOTE_KIND
SOURCE_DATASET = "dataset"
SOURCE_WEB = "web_result"
SOURCE_PAPER_METADATA = "paper_metadata"
SOURCE_TYPES = (
    SOURCE_PAPER_SPAN,
    SOURCE_EXPERIMENT,
    SOURCE_NOTE,
    SOURCE_DATASET,
    SOURCE_WEB,
    SOURCE_PAPER_METADATA,
)

# Fixed wording for the no-evidence answer. One string, so the UI and the tests
# cannot drift apart, and so "未找到依据" is always phrased as a scope statement
# about *this box* rather than as a claim that the literature says nothing.
NO_EVIDENCE_ANSWER = "在当前课题盒子的资料中未找到足够依据，本次没有生成结论性回答。"
NO_EVIDENCE_HINT = "可以补充相关论文或笔记，或把问题拆得更具体后重试。"


def _clean(data: dict[str, Any], cls: type) -> dict[str, Any]:
    """Drop keys this version does not know instead of failing on a newer record."""

    known = {f.name for f in fields(cls)}
    return {key: value for key, value in data.items() if key in known}


@dataclass
class SourceRef:
    """Where a citation actually lives, whatever the material type."""

    source_type: str
    source_id: str
    box_id: str
    label: str | None = None
    locator: str | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        if self.source_type not in SOURCE_TYPES:
            raise ValueError(f"未知的 SourceRef.source_type：{self.source_type!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "source_id": self.source_id,
            "box_id": self.box_id,
            "label": self.label,
            "locator": self.locator,
            "url": self.url,
        }


@dataclass
class Citation:
    """Contract section 8 `Citation` (paper fields unchanged) plus `source_ref`."""

    evidence_id: str
    paper_id: str | None
    quote: str
    page_start: int | None = None
    relevance: float | None = None
    source_ref: SourceRef | None = None
    section: str | None = None
    paragraph_index: int | None = None
    quote_is_verbatim: bool = True

    @property
    def source_type(self) -> str:
        return self.source_ref.source_type if self.source_ref else SOURCE_PAPER_SPAN

    @property
    def is_paper_backed(self) -> bool:
        """Whether the quote comes out of a paper span.

        A card field is cited with the span that supports that field, so it is
        paper-backed *and* carries an `experiment_card` source ref: the two
        questions — "whose words are these" and "which box object was I reading" —
        are answered separately rather than by overloading one field.
        """

        return bool(self.paper_id) and self.source_type in (SOURCE_PAPER_SPAN, SOURCE_EXPERIMENT)

    def __post_init__(self) -> None:
        if not self.evidence_id:
            raise ValueError("Citation.evidence_id 不能为空")
        if self.is_paper_backed != bool(self.paper_id):
            raise ValueError("论文引用必须同时给出 paper_id 与可回查的 evidence_id")
        if self.relevance is not None and not 0.0 <= float(self.relevance) <= 1.0:
            raise ValueError("Citation.relevance 是 4.2 的 0-1 排序分，越界说明填错了字段")

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "paper_id": self.paper_id,
            "quote": self.quote,
            "page_start": self.page_start,
            "relevance": self.relevance,
            "source_ref": self.source_ref.to_dict() if self.source_ref else None,
            "section": self.section,
            "paragraph_index": self.paragraph_index,
            "quote_is_verbatim": self.quote_is_verbatim,
        }


@dataclass
class AnswerClaim:
    """One statement in the answer, typed, with the evidence ids behind it.

    `citation_indexes` are 1-based positions in `QARecord.citations`; the renderer
    turns them into the ``[n]`` markers that sit directly after the statement, which
    is what keeps a citation attached to the sentence it supports.
    """

    kind: str
    text: str
    evidence_ids: list[str] = field(default_factory=list)
    citation_indexes: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.kind not in CLAIM_KINDS:
            raise ValueError(f"未知的 AnswerClaim.kind：{self.kind!r}")

    @property
    def kind_label(self) -> str:
        return CLAIM_KIND_LABELS[self.kind]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "kind_label": self.kind_label,
            "text": self.text,
            "evidence_ids": list(self.evidence_ids),
            "citation_indexes": list(self.citation_indexes),
        }


@dataclass
class ConflictValue:
    """One side of a disagreement: what that source reports, in its own words."""

    value: str
    unit: str | None
    evidence_id: str
    paper_id: str | None
    locator: str | None
    quote: str


@dataclass
class ConflictReport:
    """Two box materials reporting different values for the same measure.

    Deliberately no "correct" side: the answer shows each report with its own
    citation, and `note` tells the reader that nothing was reconciled.
    """

    metric: str
    unit: str | None
    values: list[ConflictValue] = field(default_factory=list)
    note: str = "两份资料在该指标上的报告不一致，已分别列出，本次未判断哪一份更正确。"

    @property
    def distinct_papers(self) -> int:
        return len({value.paper_id for value in self.values})

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "unit": self.unit,
            "note": self.note,
            "distinct_papers": self.distinct_papers,
            "values": [
                {
                    "value": value.value,
                    "unit": value.unit,
                    "evidence_id": value.evidence_id,
                    "paper_id": value.paper_id,
                    "locator": value.locator,
                    "quote": value.quote,
                }
                for value in self.values
            ],
        }


@dataclass
class DroppedItem:
    """One citation or claim that did not pass the gate, with its reason."""

    subject: str
    reason: str
    message: str
    evidence_id: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "reason": self.reason,
            "message": self.message,
            "evidence_id": self.evidence_id,
            "detail": dict(self.detail),
        }


@dataclass
class VerificationReport:
    """Audit trail for one answer: what was retrieved, kept, refused.

    `relevance_is_not_confidence` is part of the payload on purpose — a UI that
    sorts citations by score must be able to read, from the data, that the score
    came from keyword retrieval and says nothing about truth.
    """

    retrieved_sources: int = 0
    usable_sources: int = 0
    claims_proposed: int = 0
    claims_kept: int = 0
    claims_rejected: list[DroppedItem] = field(default_factory=list)
    citations_dropped: list[DroppedItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    retry_used: bool = False
    relevance_is_not_confidence: bool = True

    @property
    def warnings(self) -> list[str]:
        """User-facing notes about what the gate removed.

        Contract section 1 requires `partial` answers to explain the missing scope,
        and these are exactly those explanations.
        """

        out: list[str] = []
        for item in self.citations_dropped:
            out.append(f"引用未采用：{item.message}")
        for item in self.claims_rejected:
            out.append(f"说法未写入回答：{item.message}")
        if self.retrieved_sources > self.usable_sources:
            out.append(
                f"检索命中 {self.retrieved_sources} 条，其中 {self.usable_sources} 条可作为依据。"
            )
        out.extend(self.notes)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "retrieved_sources": self.retrieved_sources,
            "usable_sources": self.usable_sources,
            "claims_proposed": self.claims_proposed,
            "claims_kept": self.claims_kept,
            "claims_rejected": [item.to_dict() for item in self.claims_rejected],
            "citations_dropped": [item.to_dict() for item in self.citations_dropped],
            "notes": list(self.notes),
            "retry_used": self.retry_used,
            "relevance_is_not_confidence": self.relevance_is_not_confidence,
        }


@dataclass
class QARecord:
    """Contract section 8, plus the optional task-4.3 and task-4.5 additions.

    Task 4.5 adds only links to its own record types, all with defaults so a stored
    4.3 record loads unchanged: `task_type`/`request_id` say which routed task wrote
    this answer, `sub_task_ids`/`parent_qa_id` connect a mixed request to its
    children, and `needs_input` holds the section-13 `NeedsInput` list of a request
    that stopped before guessing.
    """

    id: str
    box_id: str
    question: str
    answer_type: str
    citations: list[Citation] = field(default_factory=list)
    processing_status: str = ProcessingStatus.PROCESSING.value
    schema_version: str = SCHEMA_VERSION
    answer: str | None = None
    error: ErrorInfo | None = None
    claims: list[AnswerClaim] = field(default_factory=list)
    conflicts: list[ConflictReport] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    verification: VerificationReport | None = None
    client_kind: str | None = None
    created_at: str = field(default_factory=utc_now)
    completed_at: str | None = None
    task_type: str | None = None
    request_id: str | None = None
    needs_input: list[dict[str, Any]] = field(default_factory=list)
    sub_task_ids: list[str] = field(default_factory=list)
    parent_qa_id: str | None = None
    task_result: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.answer_type not in ANSWER_TYPES:
            raise ValueError(f"未知的 answer_type：{self.answer_type!r}")

    @property
    def has_citations(self) -> bool:
        return bool(self.citations)

    def to_dict(self) -> dict[str, Any]:
        """Contract field order first, task-4.3 additions after."""

        payload: dict[str, Any] = {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "question": self.question,
            "answer": self.answer,
            "answer_type": self.answer_type,
            "citations": [citation.to_dict() for citation in self.citations],
            "processing_status": self.processing_status,
            "error": self.error.to_dict() if self.error else None,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "claims": [claim.to_dict() for claim in self.claims],
            "conflicts": [conflict.to_dict() for conflict in self.conflicts],
            "unanswered": list(self.unanswered),
            "warnings": list(self.warnings),
            "verification": self.verification.to_dict() if self.verification else None,
            "client_kind": self.client_kind,
            "task_type": self.task_type,
            "request_id": self.request_id,
            "needs_input": [dict(item) for item in self.needs_input],
            "sub_task_ids": list(self.sub_task_ids),
            "parent_qa_id": self.parent_qa_id,
            "task_result": self.task_result,
        }
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "QARecord":
        data = _clean(raw, cls)
        data["citations"] = [_citation_from_dict(item) for item in raw.get("citations", [])]
        data["claims"] = [
            AnswerClaim(
                kind=item.get("kind", KIND_PAPER_FACT),
                text=item.get("text", ""),
                evidence_ids=list(item.get("evidence_ids", [])),
                citation_indexes=list(item.get("citation_indexes", [])),
            )
            for item in raw.get("claims", [])
        ]
        data["conflicts"] = [_conflict_from_dict(item) for item in raw.get("conflicts", [])]
        if raw.get("error"):
            data["error"] = ErrorInfo(**_clean(raw["error"], ErrorInfo))
        else:
            data["error"] = None
        if raw.get("verification"):
            data["verification"] = _verification_from_dict(raw["verification"])
        else:
            data["verification"] = None
        return cls(**data)


def _citation_from_dict(raw: dict[str, Any]) -> Citation:
    data = _clean(raw, Citation)
    ref = raw.get("source_ref")
    data["source_ref"] = SourceRef(**_clean(ref, SourceRef)) if ref else None
    return Citation(**data)


def _conflict_from_dict(raw: dict[str, Any]) -> ConflictReport:
    return ConflictReport(
        metric=raw.get("metric", ""),
        unit=raw.get("unit"),
        note=raw.get("note", ConflictReport.note),
        values=[
            ConflictValue(
                value=item.get("value", ""),
                unit=item.get("unit"),
                evidence_id=item.get("evidence_id", ""),
                paper_id=item.get("paper_id"),
                locator=item.get("locator"),
                quote=item.get("quote", ""),
            )
            for item in raw.get("values", [])
        ],
    )


def _verification_from_dict(raw: dict[str, Any]) -> VerificationReport:
    return VerificationReport(
        retrieved_sources=raw.get("retrieved_sources", 0),
        usable_sources=raw.get("usable_sources", 0),
        claims_proposed=raw.get("claims_proposed", 0),
        claims_kept=raw.get("claims_kept", 0),
        claims_rejected=[_dropped(item) for item in raw.get("claims_rejected", [])],
        citations_dropped=[_dropped(item) for item in raw.get("citations_dropped", [])],
        notes=[str(item) for item in raw.get("notes", [])],
        retry_used=raw.get("retry_used", False),
        relevance_is_not_confidence=raw.get("relevance_is_not_confidence", True),
    )


def _dropped(raw: dict[str, Any]) -> DroppedItem:
    return DroppedItem(
        subject=raw.get("subject", ""),
        reason=raw.get("reason", ""),
        message=raw.get("message", ""),
        evidence_id=raw.get("evidence_id"),
        detail=dict(raw.get("detail", {})),
    )


@dataclass
class QaResult:
    """Outcome of one question, shaped for `labbox.parsing.models.async_response`.

    `record` is `None` only for a request refused before any box was established:
    there is nothing to attribute to a `box_id`, so nothing may be saved.
    """

    status: ProcessingStatus
    record: QARecord | None = None
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    def to_payload(self) -> dict[str, Any]:
        return {"qa": self.record.to_dict() if self.record else None}
