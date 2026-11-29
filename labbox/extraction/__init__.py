"""Task 3.6 — experiment information extraction for LabBox research boxes.

Public surface for the UI layer:

    from labbox.extraction import (
        extract_experiments, extract_from_store, audit_provenance, ExperimentInfo,
    )

    result = extract_from_store(store, box_id=box_id, paper_id=paper_id)
    problems = audit_provenance(result.records, store.spans(box_id, paper_id=paper_id))

Extraction reads only the `EvidenceSpan[]` produced by task 3.2, so every
structured field walks back to paper text. Nothing is filled in from domain
knowledge, another box, or another paper, and machine-extracted entries are
never `confirmed` — that status belongs to the user's review action.
"""

from __future__ import annotations

from .errors import (
    INPUT_UNREADABLE,
    NO_EXPERIMENT_INFO,
    ExtractionError,
)
from .extractor import extract_experiments, extract_from_payload, extract_from_store
from .models import (
    ExperimentInfo,
    ExtractionResult,
    StructuredValue,
    Variable,
    limitation_key,
    name_key,
    research_object_key,
)
from .validation import audit_provenance, status_is_consistent
from .values import Quantity, parse_quantity

__all__ = [
    "ExperimentInfo",
    "ExtractionError",
    "ExtractionResult",
    "Quantity",
    "StructuredValue",
    "Variable",
    "audit_provenance",
    "extract_experiments",
    "extract_from_payload",
    "extract_from_store",
    "limitation_key",
    "name_key",
    "parse_quantity",
    "research_object_key",
    "status_is_consistent",
    "INPUT_UNREADABLE",
    "NO_EXPERIMENT_INFO",
]
