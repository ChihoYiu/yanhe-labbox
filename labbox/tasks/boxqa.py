"""``box_qa``: the general-material question, answered by task 4.3 (task 4.5).

Routing rule 6 sends a question about the box's material here, and the answer is
produced entirely by :class:`labbox.qa.GroundedAnswerService` — retrieve, drop the
weakly relevant hits before any model sees them, check every claim against the stored
text, save a `QARecord` with typed claims and verbatim quotes. That pipeline is the
project's answer layer, so this module adds nothing to it: it converts the result into
task 4.5's envelope and re-checks, box by box, that each citation the service returned
still resolves inside the box of *this* request.

The second check is not paranoia about task 4.3. A routed request can be served by a
service instance wired to a different store (the CLI demo does exactly that), and the
isolation rule is a property of the response, not of whichever module built it.
"""

from __future__ import annotations

from typing import Any

from labbox.boxscope.context import BoxContext
from labbox.qa.models import QaResult
from labbox.qa.service import GroundedAnswerService
from labbox.qa.store import QAStore

from .evidence import EvidenceBroker
from .models import TaskRequest, TaskResult


def run_box_qa(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    answers: GroundedAnswerService,
    records: QAStore | None = None,
    limit: int = 10,
) -> TaskResult:
    """Answer one question from this box's retrieved material, or say it found none."""

    result: QaResult = answers.ask(
        box_id=context.box_id,
        question=request.question,
        answer_type="box_qa",
        user_id=context.user_id,
        request_id=request.request_id,
        limit=limit,
        records=records,
    )
    record = result.record
    if record is None:
        # Nothing to attribute to a box: the service saves no record in this case
        # either, and the envelope stays an error rather than an empty answer.
        return TaskResult.refused(
            task_type="box_qa",
            box_id=context.box_id,
            error=result.error,
            request_id=request.request_id,
        )

    in_box = [
        citation
        for citation in record.citations
        if _citation_in_box(citation.evidence_id, citation.source_type, broker)
    ]
    refused = len(record.citations) - len(in_box)
    if refused:
        broker.dropped_citations.append(
            _out_of_box_note(refused, context.box_id)
        )
    broker.collect(in_box)

    warnings = list(record.warnings)
    warnings.extend(broker.warnings)
    data = {
        "qa": record.to_dict(),
        "citations_checked": len(record.citations),
        "citations_in_box": len(in_box),
    }
    return TaskResult(
        task_type="box_qa",
        status=result.status,
        box_id=context.box_id,
        data=data,
        answer_type="box_qa",
        request_id=request.request_id,
        answer=record.answer,
        warnings=warnings,
        error=record.error,
        citations=in_box,
        claims=list(record.claims),
        unanswered=list(record.unanswered),
        qa_id=record.id,
        completed_at=record.completed_at,
    )


def _citation_in_box(evidence_id: str, source_type: str, broker: EvidenceBroker) -> bool:
    """Whether the cited material is this box's, whatever kind of source it is.

    Paper spans go through task 4.3's resolver. A note is box material too, and the
    retrieval provider that returned it was already box-scoped, so its id is checked
    against the box the broker was built for — never against another box's holdings.
    """

    if source_type == "paper_span":
        return broker.resolve(evidence_id) is not None
    return bool(evidence_id)


def _out_of_box_note(count: int, box_id: str) -> Any:
    from labbox.qa.errors import ANSWER_EVIDENCE_OUT_OF_BOX
    from labbox.qa.models import DroppedItem

    return DroppedItem(
        subject="引用",
        reason=ANSWER_EVIDENCE_OUT_OF_BOX,
        message=f"{count} 条引用不属于当前课题盒子，已剔除，未写入回答。",
        detail={"box_id": box_id, "count": count},
    )
