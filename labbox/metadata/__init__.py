"""Task 3.3 — paper metadata extraction for LabBox imports.

Public surface for the UI layer:

    from labbox.metadata import extract_from_parse_result, extract_from_store, apply_review

`extract_*` returns a `MetadataResult`: contract-shaped `processing_status`,
per-field `review_status` (`pending` / `needs_review`, never `confirmed`) and
the `EvidenceSpan` ids member A links back to the paper.
"""

from __future__ import annotations

from .errors import (
    META_INPUT_UNREADABLE,
    META_NO_METADATA,
    META_PAPER_NOT_FOUND,
    META_REVIEW_INVALID,
    MetadataError,
)
from .extractor import (
    extract_from_parse_result,
    extract_from_store,
    extract_metadata,
)
from .models import (
    FIELD_LABELS,
    METADATA_FIELDS,
    FieldFinding,
    MetadataResult,
    PaperDocument,
)
from .review import apply_review, confirm_fields, unresolved_fields

__all__ = [
    "FIELD_LABELS",
    "METADATA_FIELDS",
    "META_INPUT_UNREADABLE",
    "META_NO_METADATA",
    "META_PAPER_NOT_FOUND",
    "META_REVIEW_INVALID",
    "FieldFinding",
    "MetadataError",
    "MetadataResult",
    "PaperDocument",
    "apply_review",
    "confirm_fields",
    "extract_from_parse_result",
    "extract_from_store",
    "extract_metadata",
    "unresolved_fields",
]
