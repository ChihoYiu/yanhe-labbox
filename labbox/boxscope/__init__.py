"""Task 4.1 — 盒子资料隔离 (per-project-box material isolation).

One box scope, applied everywhere material is written, indexed, read or quoted:

* `context` — `resolve_box_context()` turns a request into a validated
  `BoxContext`, or refuses with `BOX_CONTEXT_REQUIRED` / `BOX_ACCESS_DENIED`.
  Nothing in this package accepts a caller-supplied scope it has not resolved.
* `registry` — the box + membership records the context is checked against. The
  project has no auth service yet, so this is the in-memory stand-in that a real
  ACL store can replace without changing call sites.
* `index` — `BoxIndex`: chunks stored per box, each carrying `box_id` plus the
  id of the object it came from. `records(box_id)` reads exactly one partition,
  so scoping happens before any candidate is scored — never "search everything,
  then filter".
* `retrieval` — search, citation and agent-context reads that only ever look
  inside the request's box, and refuse foreign ids without disclosing them.
* `material` — the write side: import material into a box, stamping `box_id`
  from the verified scope rather than from whatever the payload claimed.
* `qa` — box-scoped cache keys, per-(box, session) memory and the evidence gate
  an answer has to pass before it is returned.

Refusals never guess: an index record with a missing or contradictory `box_id` is
quarantined and reported as `needs_reindex`, and it stops being a retrieval
candidate the moment it is detected.
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "ANSWER_EVIDENCE_OUT_OF_BOX",
    "BOX_ACCESS_DENIED",
    "BOX_CONTEXT_REQUIRED",
    "BOX_ID_CONFLICT",
    "BOX_NOT_FOUND",
    "BoxCache",
    "BoxContext",
    "BoxIndex",
    "BoxIsolationError",
    "BoxMaterial",
    "BoxMember",
    "BoxMemory",
    "BoxRegistry",
    "BoxScopeError",
    "CROSS_BOX_REFERENCE",
    "INDEX_BOX_MISMATCH",
    "INDEX_RECORD_UNSCOPED",
    "INDEX_SOURCE_MISSING",
    "INDEX_WRITE_DENIED",
    "IndexRecord",
    "QuarantinedRecord",
    "RetrievalHit",
    "SCOPE_MISMATCH",
    "agent_context",
    "citations",
    "cross_box_reference",
    "message_for_code",
    "normalize_box_id",
    "resolve_box_context",
    "search",
]

# Names are imported on first use rather than here. `parsing.cli` and the other
# tasks' modules only need `labbox.boxscope.errors`; loading `material` eagerly
# would drag in the note, dataset and experiment stores, so a half-finished edit
# anywhere in those packages would take the isolation vocabulary down with it.
_EXPORTS = {
    "ANSWER_EVIDENCE_OUT_OF_BOX": "errors",
    "BOX_ACCESS_DENIED": "errors",
    "BOX_CONTEXT_REQUIRED": "errors",
    "BOX_ID_CONFLICT": "errors",
    "BOX_NOT_FOUND": "errors",
    "CROSS_BOX_REFERENCE": "errors",
    "INDEX_BOX_MISMATCH": "errors",
    "INDEX_RECORD_UNSCOPED": "errors",
    "INDEX_SOURCE_MISSING": "errors",
    "INDEX_WRITE_DENIED": "errors",
    "SCOPE_MISMATCH": "errors",
    "BoxIsolationError": "errors",
    "BoxScopeError": "errors",
    "cross_box_reference": "errors",
    "message_for_code": "errors",
    "BoxContext": "context",
    "normalize_box_id": "context",
    "resolve_box_context": "context",
    "BoxIndex": "index",
    "IndexRecord": "index",
    "QuarantinedRecord": "index",
    "BoxMaterial": "material",
    "BoxCache": "qa",
    "BoxMemory": "qa",
    "BoxMember": "registry",
    "BoxRegistry": "registry",
    "RetrievalHit": "retrieval",
    "agent_context": "retrieval",
    "citations": "retrieval",
    "search": "retrieval",
}


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))
