"""Task 4.3 — 带依据问答 (answers that cite their evidence).

Public surface for the UI layer:

    from labbox.qa import GroundedAnswerService, DevExtractiveClient, QAStore

An answer is built from what the box's retrieval returned for that question, and
every sentence keeps the citation that supports it:

    service = GroundedAnswerService(store=paper_store, client=DevExtractiveClient())
    result = service.ask(box_id=box, question="不同 pH 下的吸附效果如何？")
    payload = async_response(result)   # contract section 10

`result.record` carries `QARecord`: `answer`, `claims` (typed 论文事实／综合归纳／
建议), `citations` (verbatim `quote` plus `source_ref`), `conflicts`, `unanswered`
and `verification` — so the screen can show what an answer stands on and what the
gate refused to say.
"""

from __future__ import annotations

from .client import (
    AnswerClient,
    AnswerDraft,
    AnswerRequest,
    ClaimDraft,
    call_answer,
)
from .dev_client import DEV_WARNING, DevExtractiveClient
from .errors import (
    ANSWER_CLIENT_EMPTY,
    ANSWER_CLIENT_FAILED,
    ANSWER_CLIENT_UNAVAILABLE,
    ANSWER_EVIDENCE_OUT_OF_BOX,
    ANSWER_TYPE_UNKNOWN,
    BOX_CONTEXT_REQUIRED,
    CITATION_EVIDENCE_UNKNOWN,
    CITATION_QUOTE_NOT_IN_SOURCE,
    CLAIM_CONTRADICTS_CITATION,
    CLAIM_KIND_SOURCE_MISMATCH,
    CLAIM_NOT_GROUNDED,
    CLAIM_NUMBER_UNSUPPORTED,
    GROUNDING_CODES,
    GROUNDING_FAILED,
    QUESTION_EMPTY,
    RETRIEVAL_FAILED,
    SOURCE_RESOLVER_MISSING,
    SYNTHESIS_NEEDS_SOURCES,
    SUGGESTION_MASKED_AS_FACT,
    AnswerError,
)
from .models import (
    ANSWER_TYPES,
    CLAIM_KINDS,
    KIND_BOX_RECORD,
    KIND_COMPUTED_RESULT,
    KIND_PAPER_FACT,
    KIND_SUGGESTION,
    KIND_SYNTHESIS,
    NO_EVIDENCE_ANSWER,
    SOURCE_PAPER_SPAN,
    SOURCE_TYPES,
    AnswerClaim,
    Citation,
    ConflictReport,
    ConflictValue,
    DroppedItem,
    QARecord,
    QaResult,
    SourceRef,
    VerificationReport,
)
from .service import GroundedAnswerService, render_answer
from .sources import (
    AnswerRetrieval,
    CardRef,
    NoteResolver,
    PaperSpanResolver,
    RetrievalBridge,
    RetrievalBundle,
    ResolvedSource,
    RetrievedSource,
    SourceResolver,
    build_default_bridge,
    default_resolvers,
    resolver_for,
    sources_for_item,
)
from .store import QAStore
from .verify import (
    CONFLICT_WARNING,
    GateResult,
    GroundingSettings,
    VerifiedAnswer,
    detect_conflicts,
    gate_sources,
    verbatim_quote,
    verify_draft,
)

__all__ = [
    # service
    "GroundedAnswerService",
    "render_answer",
    "QARecord",
    "QaResult",
    "QAStore",
    "Citation",
    "SourceRef",
    "AnswerClaim",
    "ConflictReport",
    "ConflictValue",
    "DroppedItem",
    "VerificationReport",
    # clients
    "AnswerClient",
    "AnswerRequest",
    "AnswerDraft",
    "ClaimDraft",
    "call_answer",
    "DevExtractiveClient",
    "DEV_WARNING",
    # retrieval seam (task 4.2 is the only source of material)
    "RetrievedSource",
    "ResolvedSource",
    "RetrievalBundle",
    "RetrievalBridge",
    "AnswerRetrieval",
    "SourceResolver",
    "CardRef",
    "PaperSpanResolver",
    "NoteResolver",
    "build_default_bridge",
    "default_resolvers",
    "resolver_for",
    "sources_for_item",
    # grounding gate
    "GroundingSettings",
    "GateResult",
    "VerifiedAnswer",
    "gate_sources",
    "verify_draft",
    "detect_conflicts",
    "verbatim_quote",
    "CONFLICT_WARNING",
    # enums and codes
    "ANSWER_TYPES",
    "CLAIM_KINDS",
    "KIND_PAPER_FACT",
    "KIND_SYNTHESIS",
    "KIND_SUGGESTION",
    "KIND_BOX_RECORD",
    "KIND_COMPUTED_RESULT",
    "SOURCE_TYPES",
    "SOURCE_PAPER_SPAN",
    "NO_EVIDENCE_ANSWER",
    "AnswerError",
    "BOX_CONTEXT_REQUIRED",
    "ANSWER_EVIDENCE_OUT_OF_BOX",
    "GROUNDING_CODES",
    "QUESTION_EMPTY",
    "ANSWER_TYPE_UNKNOWN",
    "RETRIEVAL_FAILED",
    "ANSWER_CLIENT_UNAVAILABLE",
    "ANSWER_CLIENT_FAILED",
    "ANSWER_CLIENT_EMPTY",
    "GROUNDING_FAILED",
    "CITATION_EVIDENCE_UNKNOWN",
    "CITATION_QUOTE_NOT_IN_SOURCE",
    "CLAIM_NOT_GROUNDED",
    "CLAIM_NUMBER_UNSUPPORTED",
    "CLAIM_CONTRADICTS_CITATION",
    "SYNTHESIS_NEEDS_SOURCES",
    "SUGGESTION_MASKED_AS_FACT",
    "CLAIM_KIND_SOURCE_MISMATCH",
    "SOURCE_RESOLVER_MISSING",
]
