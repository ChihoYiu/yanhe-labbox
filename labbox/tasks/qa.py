"""Contract section 8 records for task 4.5 — the classes stay owned by task 4.3.

`QARecord`, `Citation`, `AnswerClaim` and `QAStore` live in :mod:`labbox.qa`: that
package already writes the box-scoped, citation-checked answers this task routes to.
Defining a second set here would give member A two `Citation` shapes to render and two
stores to keep in sync, so this module only converts a `TaskResult` into one of their
records and re-exports the names the task layer imports.

`task_result` is the one field a routed task needs and a question-answer record does
not carry: the structured payload (`summaries`, `comparison_dimensions`,
`experiments`, `metrics`) is what a screen re-opens later, and section 13's rule is
that such data never lives only in `answer`.
"""

from __future__ import annotations

from typing import Any, Iterable

from labbox.parsing.models import new_id
from labbox.qa.models import (
    ANSWER_TYPES,
    CLAIM_KINDS,
    KIND_COMPUTED_RESULT,
    KIND_PAPER_FACT,
    KIND_SUGGESTION,
    KIND_SYNTHESIS,
    AnswerClaim,
    Citation,
    ConflictReport,
    ConflictValue,
    QARecord,
    SourceRef,
    VerificationReport,
)
from labbox.qa.store import QAStore

__all__ = [
    "ANSWER_TYPES",
    "CLAIM_KINDS",
    "KIND_COMPUTED_RESULT",
    "KIND_PAPER_FACT",
    "KIND_SUGGESTION",
    "KIND_SYNTHESIS",
    "AnswerClaim",
    "Citation",
    "ConflictReport",
    "ConflictValue",
    "QARecord",
    "QAStore",
    "SourceRef",
    "VerificationReport",
    "record_from_result",
]


def record_from_result(
    result: Any,
    *,
    question: str,
    answer_type: str | None = None,
    parent_qa_id: str | None = None,
    sub_task_ids: Iterable[str] = (),
    id: str | None = None,
) -> QARecord:
    """The section 8 record of one task result, in the shape task 4.3 already saves."""

    return QARecord(
        id=id or new_id(),
        box_id=result.box_id,
        question=question,
        answer_type=answer_type or result.answer_type,
        answer=result.answer,
        citations=list(result.citations),
        claims=list(getattr(result, "claims", [])),
        processing_status=result.status.value,
        error=result.error,
        warnings=list(result.warnings),
        unanswered=list(getattr(result, "unanswered", [])),
        needs_input=[item.to_dict() for item in result.needs_input],
        task_type=result.task_type,
        request_id=result.request_id,
        task_result=result.to_dict(),
        completed_at=result.completed_at,
        parent_qa_id=parent_qa_id,
        sub_task_ids=list(sub_task_ids),
    )
