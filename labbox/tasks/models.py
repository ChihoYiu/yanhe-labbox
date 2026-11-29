"""Task-mode value objects for task 4.5 (任务模式与路由).

Field names, enum values and the null-vs-``[]`` rules mirror
``docs/数据结构与接口字段约定.md`` so member A can render a task result without a
translation layer, the way ``labbox.parsing.models`` does for ``Paper``.

What this task adds on top of the contract, all of it documented in section 13:

* :class:`TaskResult` — the one envelope every task handler returns, so the UI
  switches on ``task_type`` + ``processing_status`` instead of five different
  payload shapes.
* :class:`NeedsInput` — a structured "what I still need from you" entry. The
  contract has ``ErrorInfo`` for failures and ``warnings`` for partial results,
  but nothing that lets a handler stop before guessing, which rule 8 requires.
* :class:`SubTask` — one entry of an ordered plan for a mixed request, so a
  comparison and a summary in the same message keep their own inputs, results
  and citations instead of collapsing into one unparseable paragraph.
* :class:`ComparisonDimension` — the per-dimension view section 9's
  ``AnalysisResult`` has no field for.

No handler may put structured facts only into free text: ``data`` always carries
them, and ``answer`` is a rendering of ``data``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from labbox.parsing.models import (
    SCHEMA_VERSION,
    ErrorInfo,
    ProcessingStatus,
    ReviewStatus,
    new_id,
    utc_now,
)

from .qa import ANSWER_TYPES, AnswerClaim, Citation, ConflictReport

# The five task types of section "任务类型" in the task brief.
TASK_TYPES = (
    "paper_summary",
    "experiment_extraction",
    "paper_comparison",
    "data_analysis",
    "box_qa",
)

# Contract section 8 `answer_type` is `labbox.qa.models.ANSWER_TYPES`, re-exported
# here: `task_plan` was added there, in one place, so a record saved by a task and a
# record saved by task 4.3's service switch on the same vocabulary.

# `data_analysis` answers a question about the user's own data, which section 8
# already calls `data_question`; the other task types keep their own name.
TASK_TYPE_TO_ANSWER_TYPE = {
    "paper_summary": "paper_summary",
    "experiment_extraction": "experiment_extraction",
    "paper_comparison": "paper_comparison",
    "data_analysis": "data_question",
    "box_qa": "box_qa",
}

TASK_TYPE_LABELS = {
    "paper_summary": "论文总结",
    "experiment_extraction": "实验条件提取",
    "paper_comparison": "跨论文比较",
    "data_analysis": "数据分析",
    "box_qa": "课题盒子问答",
    "task_plan": "多任务计划",
}

# Section 9 `comparability_status` and section 1 `review_status` vocabularies.
COMPARABILITY_STATUSES = ("comparable", "needs_confirmation", "not_comparable")

# Statements in a task answer are task 4.3's typed `AnswerClaim`s, so 论文事实／
# 综合归纳／建议 are distinguished the same way in a summary, a comparison and a QA
# answer. Task 4.5 adds one kind there, `computed_result`, for numbers that came out
# of the analysis code rather than out of a paper.


def answer_type_for(task_type: str) -> str:
    return TASK_TYPE_TO_ANSWER_TYPE.get(task_type, task_type)


def task_label(task_type: str) -> str:
    return TASK_TYPE_LABELS.get(task_type, task_type)


@dataclass
class NeedsInput:
    """A key input the task cannot proceed without (routing rule 8).

    ``field`` is what the UI has to bind the answer to — it doubles as the
    ``ErrorInfo.details.missing`` entry, so a caller can switch on it without
    parsing Chinese text. ``options`` carries the concrete candidates (the papers in
    the box, the columns of the dataset) that make the prompt answerable in one
    click instead of a follow-up question.
    """

    field: str
    prompt: str
    reason: str | None = None
    options: list[dict[str, Any]] = field(default_factory=list)
    task_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "prompt": self.prompt,
            "reason": self.reason,
            "options": [dict(option) for option in self.options],
            "task_type": self.task_type,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "NeedsInput":
        return cls(
            field=str(raw.get("field") or ""),
            prompt=str(raw.get("prompt") or ""),
            reason=raw.get("reason"),
            options=[dict(option) for option in raw.get("options") or []],
            task_type=raw.get("task_type"),
        )


# --- request and routing -----------------------------------------------------


@dataclass
class TaskRequest:
    """One user request inside exactly one box.

    ``task_type`` is the explicit UI selection; when it is ``None`` the router has
    to infer it (rule 1 says a selection always wins when present). ``method`` and
    ``variable_mappings`` only mean something to ``data_analysis``.
    """

    box_id: str
    question: str
    task_type: str | None = None
    paper_ids: list[str] = field(default_factory=list)
    dataset_ids: list[str] = field(default_factory=list)
    # Optional for every task; the comparability check (task 5.4) uses it to read
    # one specific card instead of every card of a paper.
    experiment_info_ids: list[str] = field(default_factory=list)
    variable_mappings: list[dict[str, Any]] = field(default_factory=list)
    method: str | None = None
    # Data-side context and confirmed unit conversions for the comparability
    # check (task 5.4). Both are optional; omitting them keeps every check
    # conservative (`not_reported` / `conversion_required`).
    data_context: dict[str, Any] | None = None
    unit_conversions: list[dict[str, Any]] = field(default_factory=list)
    # Task 5.5. `fit_options` carries the fit model, target units, grouping column,
    # fit range and alignment key; nothing in it is inferred. A confirmation is a
    # separate request: it names the preflight it approves and must carry that
    # preflight's fingerprint, so `confirmed: true` alone is never read as consent.
    fit_options: dict[str, Any] = field(default_factory=dict)
    analysis_id: str | None = None
    fit_confirmation: dict[str, Any] | None = None
    user_id: str | None = None
    request_id: str = field(default_factory=new_id)
    segment: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "box_id": self.box_id,
            "question": self.question,
            "task_type": self.task_type,
            "paper_ids": list(self.paper_ids),
            "dataset_ids": list(self.dataset_ids),
            "experiment_info_ids": list(self.experiment_info_ids),
            "variable_mappings": [dict(item) for item in self.variable_mappings],
            "method": self.method,
            "data_context": dict(self.data_context) if self.data_context else None,
            "unit_conversions": [
                dict(item) for item in self.unit_conversions if isinstance(item, dict)
            ],
            "fit_options": dict(self.fit_options),
            "analysis_id": self.analysis_id,
            "fit_confirmation": (
                dict(self.fit_confirmation) if self.fit_confirmation else None
            ),
            "segment": self.segment,
        }


@dataclass
class SubTask:
    """One step of an ordered plan for a mixed request (routing rule 7)."""

    task_type: str
    request: TaskRequest
    order: int = 0
    result: "TaskResult | None" = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "order": self.order,
            "task_type": self.task_type,
            "answer_type": answer_type_for(self.task_type),
            "input": {
                "segment": self.request.segment,
                "question": self.request.question,
                "paper_ids": list(self.request.paper_ids),
                "dataset_ids": list(self.request.dataset_ids),
                "experiment_info_ids": list(self.request.experiment_info_ids),
            },
            "processing_status": self.result.status.value if self.result else None,
            "result": self.result.to_payload()["data"] if self.result else None,
            "warnings": list(self.result.warnings) if self.result else [],
            "error": self.result.error.to_dict() if self.result and self.result.error else None,
            "needs_input": [item.to_dict() for item in (self.result.needs_input if self.result else [])],
            "citations": [item.to_dict() for item in (self.result.citations if self.result else [])],
        }


@dataclass
class RouteDecision:
    """What the router settled on, including why and what is still missing.

    ``rule`` names the routing rule that fired so a mis-routed request can be
    traced back in the demo output; ``candidates`` is non-empty exactly when the
    request was ambiguous and the decision is a question rather than an order.
    """

    task_type: str | None
    rule: str
    confidence: float = 0.0
    matched_terms: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    needs_input: list[NeedsInput] = field(default_factory=list)
    sub_tasks: list[SubTask] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None

    @property
    def answer_type(self) -> str | None:
        return answer_type_for(self.task_type) if self.task_type else None

    @property
    def is_plan(self) -> bool:
        return len(self.sub_tasks) > 1

    @property
    def needs_user_input(self) -> bool:
        return bool(self.needs_input) or self.task_type is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_type": self.task_type,
            "answer_type": self.answer_type,
            "rule": self.rule,
            "confidence": round(self.confidence, 3),
            "matched_terms": list(self.matched_terms),
            "candidates": list(self.candidates),
            "needs_input": [item.to_dict() for item in self.needs_input],
            "sub_tasks": [item.task_type for item in self.sub_tasks],
            "warnings": list(self.warnings),
            "error_code": self.error_code,
        }


# --- paper summary (contract: `paper_summary` result) ------------------------


@dataclass
class PaperSummary:
    """The structured summary a ``paper_summary`` task returns.

    A field stays ``None`` / ``[]`` when the retrieved spans do not state it — the
    task brief's "无法从资料确认的字段留空" — and ``missing_fields`` lists which ones so
    the UI can say 未报告 instead of rendering an empty row as if it were a finding.
    """

    paper_id: str
    title: str | None = None
    research_question: AnswerClaim | None = None
    methods: list[AnswerClaim] = field(default_factory=list)
    key_findings: list[AnswerClaim] = field(default_factory=list)
    limitations: list[AnswerClaim] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    review_status: str = ReviewStatus.PENDING.value

    def refresh_evidence_ids(self) -> list[str]:
        collected: list[str] = []
        statements: list[AnswerClaim | None] = [self.research_question]
        for bucket in (self.methods, self.key_findings, self.limitations):
            statements.extend(bucket)
        for statement in statements:
            if statement:
                collected.extend(statement.evidence_ids)
        self.evidence_ids = list(dict.fromkeys(collected))
        return self.evidence_ids

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper_id": self.paper_id,
            "title": self.title,
            "research_question": self.research_question.to_dict()
            if self.research_question
            else None,
            "methods": [item.to_dict() for item in self.methods],
            "key_findings": [item.to_dict() for item in self.key_findings],
            "limitations": [item.to_dict() for item in self.limitations],
            "evidence_ids": list(self.evidence_ids),
            "missing_fields": list(self.missing_fields),
            "review_status": self.review_status,
        }


# --- cross-paper comparison (contract: `paper_comparison` result) ------------


@dataclass
class ComparisonValue:
    """What one paper reports for one dimension, quoted with its own unit.

    ``normalized_value`` / ``normalized_unit`` are copied from the extracted
    ``StructuredValue``, which only fills them when the paper stated an unambiguous
    number; a unit nobody confirmed is therefore absent rather than converted.
    """

    paper_id: str
    paper_title: str | None = None
    raw_value: str | None = None
    normalized_value: float | str | None = None
    unit: str | None = None
    normalized_unit: str | None = None
    evidence_ids: list[str] = field(default_factory=list)
    review_status: str = ReviewStatus.PENDING.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper_id": self.paper_id,
            "paper_title": self.paper_title,
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "unit": self.unit,
            "normalized_unit": self.normalized_unit,
            "evidence_ids": list(self.evidence_ids),
            "review_status": self.review_status,
        }


@dataclass
class ComparisonDimension:
    """One comparison row: the dimension, each paper's value, and each value's source.

    ``comparability`` is per row on purpose. Two papers can report a comparable
    temperature and a non-comparable capacity in the same table, and the UI has to be
    able to grey out one row without discarding the other.
    """

    name: str
    label: str | None = None
    kind: str = "condition"
    values: list[ComparisonValue] = field(default_factory=list)
    comparability: str = "needs_confirmation"
    reasons: list[str] = field(default_factory=list)
    units_reported: list[str] = field(default_factory=list)

    @property
    def covered_paper_ids(self) -> list[str]:
        return list(dict.fromkeys(value.paper_id for value in self.values))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "comparability": self.comparability,
            "reasons": list(self.reasons),
            "units_reported": list(self.units_reported),
            "values": [value.to_dict() for value in self.values],
        }


@dataclass
class PaperComparison:
    """The result of a ``paper_comparison`` task.

    ``conclusion_allowed`` is the safety rule made explicit: it stays false unless
    every shared dimension is comparable and the conditions match, so "material A is
    better than B" can never be emitted on the back of an unconfirmed unit mapping or
    a different pH. ``per_paper_reports`` always carries what each paper said, which
    is what the UI shows when a conclusion is not allowed.
    """

    paper_ids: list[str]
    dimensions: list[ComparisonDimension] = field(default_factory=list)
    comparability_status: str = "needs_confirmation"
    condition_differences: list[str] = field(default_factory=list)
    unit_differences: list[str] = field(default_factory=list)
    conclusion_allowed: bool = False
    conclusion_note: str | None = None
    per_paper_reports: list[dict[str, Any]] = field(default_factory=list)
    experiment_info_ids: list[str] = field(default_factory=list)
    conflicts: list[ConflictReport] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper_ids": list(self.paper_ids),
            "comparison_dimensions": [item.to_dict() for item in self.dimensions],
            "comparability_status": self.comparability_status,
            "condition_differences": list(self.condition_differences),
            "unit_differences": list(self.unit_differences),
            "conclusion_allowed": self.conclusion_allowed,
            "conclusion_note": self.conclusion_note,
            "per_paper_reports": [dict(item) for item in self.per_paper_reports],
            "experiment_info_ids": list(self.experiment_info_ids),
            "conflicts": [item.to_dict() for item in self.conflicts],
        }

    def evidence_ids(self) -> list[str]:
        collected: list[str] = []
        for dimension in self.dimensions:
            for value in dimension.values:
                collected.extend(value.evidence_ids)
        return list(dict.fromkeys(collected))


# --- unified task result -----------------------------------------------------


@dataclass
class TaskResult:
    """The one envelope every handler returns (brief: 统一任务结果结构).

    ``data`` holds the task's structured payload, ``answer`` is a rendering of it —
    never the only place a number or a citation appears. ``sub_results`` is populated
    for a mixed request, and each entry keeps its own status, warnings, error and
    citations so a failed step cannot silently downgrade the whole request.

    The shape matches ``labbox.parsing.models.async_response``'s ``ResponseLike``
    protocol, so section 10's envelope comes from the existing helper.
    """

    task_type: str
    status: ProcessingStatus
    box_id: str
    data: dict[str, Any] = field(default_factory=dict)
    answer_type: str = "box_qa"
    request_id: str = field(default_factory=new_id)
    answer: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None
    citations: list[Citation] = field(default_factory=list)
    claims: list[AnswerClaim] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)
    needs_input: list[NeedsInput] = field(default_factory=list)
    route: dict[str, Any] = field(default_factory=dict)
    sub_results: list["TaskResult"] = field(default_factory=list)
    qa_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    completed_at: str | None = None

    def __post_init__(self) -> None:
        if self.completed_at is None and self.status not in (
            ProcessingStatus.QUEUED,
            ProcessingStatus.PROCESSING,
        ):
            self.completed_at = utc_now()

    # --- constructors ------------------------------------------------------

    @classmethod
    def ok(
        cls,
        *,
        task_type: str,
        box_id: str,
        data: dict[str, Any],
        status: ProcessingStatus = ProcessingStatus.COMPLETED,
        **kwargs: Any,
    ) -> "TaskResult":
        return cls(
            task_type=task_type,
            status=status,
            box_id=box_id,
            data=data,
            answer_type=answer_type_for(task_type),
            **kwargs,
        )

    @classmethod
    def refused(
        cls,
        *,
        task_type: str | None,
        box_id: str,
        error: ErrorInfo,
        needs_input: Iterable[NeedsInput] = (),
        **kwargs: Any,
    ) -> "TaskResult":
        """A task that did not run: no ``data``, an ``error``, and the prompts."""

        return cls(
            task_type=task_type or "box_qa",
            status=ProcessingStatus.FAILED,
            box_id=box_id,
            error=error,
            needs_input=list(needs_input),
            answer_type=answer_type_for(task_type) if task_type else "box_qa",
            data={},
            **kwargs,
        )

    # --- queries -----------------------------------------------------------

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    @property
    def requires_user_input(self) -> bool:
        """True when the next step belongs to the user, not to a retry."""

        return bool(self.needs_input)

    @property
    def evidence_ids(self) -> list[str]:
        return list(dict.fromkeys(citation.evidence_id for citation in self.citations))

    @property
    def all_results(self) -> list["TaskResult"]:
        """This result plus its sub-results, for citation and status roll-ups."""

        return [self, *self.sub_results]

    # --- serialisation -----------------------------------------------------

    def to_payload(self) -> dict[str, Any]:
        return {
            "data": self.data,
            "citations": [citation.to_dict() for citation in self.citations],
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "box_id": self.box_id,
            "task_type": self.task_type,
            "answer_type": self.answer_type,
            "processing_status": self.status.value,
            "data": self.data,
            "answer": self.answer,
            "warnings": list(self.warnings),
            "error": self.error.to_dict() if self.error else None,
            "needs_input": [item.to_dict() for item in self.needs_input],
            "citations": [citation.to_dict() for citation in self.citations],
            "claims": [claim.to_dict() for claim in self.claims],
            "unanswered": list(self.unanswered),
            "route": dict(self.route),
            "sub_tasks": [item.to_dict() for item in self.sub_results],
            "qa_id": self.qa_id,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }

    def to_envelope(self) -> dict[str, Any]:
        """Contract section 10 response, extended with the task-mode fields.

        ``task_type`` / ``needs_input`` / ``sub_tasks`` are additive: an older
        client that only reads ``processing_status`` + ``data`` keeps working.
        """

        from labbox.parsing.models import async_response

        envelope = async_response(self, request_id=self.request_id)
        envelope["box_id"] = self.box_id
        envelope["task_type"] = self.task_type
        envelope["answer_type"] = self.answer_type
        envelope["needs_input"] = [item.to_dict() for item in self.needs_input]
        envelope["sub_tasks"] = [item.to_dict() for item in self.sub_results]
        envelope["citations"] = [citation.to_dict() for citation in self.citations]
        envelope["claims"] = [claim.to_dict() for claim in self.claims]
        envelope["unanswered"] = list(self.unanswered)
        envelope["qa_id"] = self.qa_id
        return envelope


def overall_status(results: list[TaskResult]) -> ProcessingStatus:
    """Roll several sub-results up into one status.

    All-failed is failed, all-completed is completed, and anything in between —
    including a successful step next to a step that stopped for missing input — is
    ``partial`` with per-step detail, so a mixed request never reports a clean success
    when one part of it was refused.
    """

    if not results:
        return ProcessingStatus.FAILED
    statuses = [item.status for item in results]
    if all(item is ProcessingStatus.COMPLETED for item in statuses):
        return ProcessingStatus.COMPLETED
    if all(item is ProcessingStatus.FAILED for item in statuses):
        return ProcessingStatus.FAILED
    return ProcessingStatus.PARTIAL


def dedupe(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))
