"""Task 4.2 — 资料检索: search one project box and get traceable sources back.

Public surface for the UI layer and the question-answering layer:

    from labbox.retrieval import retrieve, RetrievalConfig, BoxRegistry, BoxMember

    result = retrieve(
        box_id=box_id,
        question="生物炭在 25 °C 下的平衡吸附量是多少？",
        papers=paper_store,          # labbox.parsing.PaperStore
        cards=experiment_store,      # labbox.experiments.ExperimentStore
        notes=note_store,            # labbox.notes.NoteStore
        user_id=user_id,
        registry=registry,           # optional; task 4.1's BoxRegistry
        config={"min_relevance": 0.3, "limit": 8},
    )
    response = result.to_response()   # contract section 10 envelope

Layering inside the package:

    config.py    relevance floor, result limits, which sources to search
    scope.py     the `BoxAccessPolicy` protocol, wired to task 4.1's box scope
    catalog.py   box-scoped recall of paper spans, experiment card fields, notes
    scoring.py   keyword relevance on a fixed 0-1 ranking scale
    models.py    `RetrievedItem` / `RetrievalResult` and the citation list
    engine.py    the pipeline: scope -> recall -> rank -> threshold -> verify
    errors.py    retrieval's own error codes (scope codes stay with task 4.1)
    cli.py       the demo entry point

What this module does *not* do: it recalls sources and reports where they came
from. It never summarises, never decides whether a paper's claim is right, and
never hands a below-threshold fragment to the answer context.
"""

from __future__ import annotations

from .catalog import RecallDoc, SourceUnavailable
from .config import (
    DEFAULT_LIMIT,
    DEFAULT_MIN_RELEVANCE,
    NO_EVIDENCE_MESSAGE,
    SOURCE_EXPERIMENT,
    SOURCE_NOTE,
    SOURCE_PAPER,
    SOURCE_TYPES,
    RetrievalConfig,
    RetrievalConfigError,
)
from .engine import retrieve, retrieve_response
from .errors import (
    RETRIEVAL_CONFIG_INVALID,
    RETRIEVAL_EMPTY_QUERY,
    RETRIEVAL_SOURCE_UNAVAILABLE,
    RetrievalError,
)
from .models import (
    MATCH_EVIDENCE,
    MATCH_ORIGINAL,
    MATCH_TRANSLATED,
    RetrievalResult,
    RetrievedItem,
    match_label,
)
from .scope import (
    BOX_ACCESS_DENIED,
    BOX_CONTEXT_REQUIRED,
    CROSS_BOX_REFERENCE,
    INDEX_BOX_MISMATCH,
    INDEX_RECORD_UNSCOPED,
    INDEX_SOURCE_MISSING,
    BoxAccessPolicy,
    BoxContext,
    BoxMember,
    BoxRegistry,
    BoxScopeError,
)

__all__ = [
    "BOX_ACCESS_DENIED",
    "BOX_CONTEXT_REQUIRED",
    "CROSS_BOX_REFERENCE",
    "DEFAULT_LIMIT",
    "INDEX_BOX_MISMATCH",
    "INDEX_RECORD_UNSCOPED",
    "INDEX_SOURCE_MISSING",
    "MATCH_EVIDENCE",
    "MATCH_ORIGINAL",
    "MATCH_TRANSLATED",
    "DEFAULT_MIN_RELEVANCE",
    "NO_EVIDENCE_MESSAGE",
    "RETRIEVAL_CONFIG_INVALID",
    "RETRIEVAL_EMPTY_QUERY",
    "RETRIEVAL_SOURCE_UNAVAILABLE",
    "SOURCE_EXPERIMENT",
    "SOURCE_NOTE",
    "SOURCE_PAPER",
    "SOURCE_TYPES",
    "BoxAccessPolicy",
    "BoxContext",
    "BoxMember",
    "BoxRegistry",
    "BoxScopeError",
    "RecallDoc",
    "RetrievalConfig",
    "RetrievalConfigError",
    "RetrievalError",
    "RetrievalResult",
    "RetrievedItem",
    "SourceUnavailable",
    "match_label",
    "retrieve",
    "retrieve_response",
]
