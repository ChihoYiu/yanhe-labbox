"""Compatibility path for the task 4.1 isolation vocabulary.

The codes, messages and the exception live in `labbox.boxscope.errors`; this
module only re-exports them so both import paths resolve to the *same* objects.
Two `BOX_*` / `INDEX_*` sets would otherwise drift apart, and member A's UI would
have to switch on whichever module a call happened to import.

One behaviour changed in the merge: `BOX_NOT_FOUND` and `BOX_ACCESS_DENIED` now
share a single wording (see `access_denied`). Distinguishing them would let a
caller enumerate box ids by their error messages, which is exactly what the
isolation rule forbids.
"""

from __future__ import annotations

from labbox.boxscope.errors import (
    ANSWER_EVIDENCE_OUT_OF_BOX,
    BOX_ACCESS_DENIED,
    BOX_CONTEXT_REQUIRED,
    BOX_ID_CONFLICT,
    BOX_NOT_FOUND,
    CROSS_BOX_REFERENCE,
    INDEX_BOX_MISMATCH,
    INDEX_RECORD_UNSCOPED,
    INDEX_SOURCE_MISSING,
    INDEX_WRITE_DENIED,
    REINDEX_CODES,
    SCOPE_MISMATCH,
    BoxIsolationError,
    BoxScopeError,
    access_denied,
    box_context_error,
    box_id_conflict,
    cross_box_reference,
    index_refused,
    message_for_code,
)

__all__ = [
    "ANSWER_EVIDENCE_OUT_OF_BOX",
    "BOX_ACCESS_DENIED",
    "BOX_CONTEXT_REQUIRED",
    "BOX_ID_CONFLICT",
    "BOX_NOT_FOUND",
    "CROSS_BOX_REFERENCE",
    "INDEX_BOX_MISMATCH",
    "INDEX_RECORD_UNSCOPED",
    "INDEX_SOURCE_MISSING",
    "INDEX_WRITE_DENIED",
    "REINDEX_CODES",
    "SCOPE_MISMATCH",
    "BoxIsolationError",
    "BoxScopeError",
    "access_denied",
    "box_context_error",
    "box_id_conflict",
    "cross_box_reference",
    "index_refused",
    "message_for_code",
]
