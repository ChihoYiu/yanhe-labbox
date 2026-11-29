"""The isolation rules a question-answering run has to obey (task 4.1).

This module owns three things and nothing else:

* `BoxCache` — cache keys that carry the box, so two boxes asking the same
  question never share an entry (rule 7);
* `BoxMemory` — conversation turns keyed per (box, session), so switching boxes
  cannot replay the previous box's chat (rule 7);
* `build_agent_context` / `check_answer_evidence` — the box-scoped evidence pack
  handed to the model, and the gate a draft answer's citations have to pass
  before it is served (rules 5 and 6).

Assembling the answer itself — retrieval depth, grounding checks, `QARecord`
shape, persistence — is task 4.3's `labbox.qa.service.GroundedAnswerService`.
Keeping that out of here is deliberate: two answer pipelines, one of which
silently ignores the box, is the failure mode this task exists to prevent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from labbox.parsing.models import ErrorInfo, ProcessingStatus

from .context import BoxContext
from .errors import ANSWER_EVIDENCE_OUT_OF_BOX, SCOPE_MISMATCH, BoxScopeError
from .retrieval import agent_context


@dataclass
class ContextSnippet:
    """One paragraph the agent is allowed to read."""

    evidence_id: str
    box_id: str
    source_type: str
    source_id: str
    paper_id: str | None
    text: str
    locator: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BoxContextPack:
    """Everything the model may see for one question — all of it from one box."""

    box_id: str
    query: str
    snippets: list[ContextSnippet] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)

    @property
    def has_evidence(self) -> bool:
        return bool(self.snippets)

    @property
    def status(self) -> str:
        return ProcessingStatus.COMPLETED.value if self.has_evidence else "no_evidence"

    def evidence_ids(self) -> list[str]:
        return [snippet.evidence_id for snippet in self.snippets]

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "query": self.query,
            "status": self.status,
            "snippet_count": len(self.snippets),
            "snippets": [snippet.to_dict() for snippet in self.snippets],
            "history": list(self.history),
        }


class BoxCache:
    """A result cache whose keys carry the box they belong to.

    Entries are stored under the digest only; `boxes()` reports which scopes are
    present so `invalidate_box` can drop one box's entries after a re-index
    without touching anyone else's.
    """

    def __init__(self) -> None:
        self._items: dict[str, Any] = {}
        self._scopes: dict[str, str] = {}
        self.rejected = 0

    def get(self, context: BoxContext, namespace: str, *parts: Any) -> Any:
        key = context.cache_key(namespace, *parts)
        owner = self._scopes.get(key)
        if owner is not None and owner != context.box_id:
            # Unreachable with a box-tagged key; counted so a future refactor that
            # drops the box from the digest shows up as a non-zero `rejected`.
            self.rejected += 1
            return None
        return self._items.get(key)

    def put(self, context: BoxContext, namespace: str, value: Any, *parts: Any) -> str:
        key = context.cache_key(namespace, *parts)
        self._items[key] = value
        self._scopes[key] = context.box_id
        return key

    def boxes(self) -> list[str]:
        return sorted(set(self._scopes.values()))

    def keys_of(self, box_id: str) -> list[str]:
        return sorted(key for key, owner in self._scopes.items() if owner == box_id)

    def invalidate_box(self, box_id: str) -> int:
        doomed = self.keys_of(box_id)
        for key in doomed:
            self._items.pop(key, None)
            self._scopes.pop(key, None)
        return len(doomed)

    def __len__(self) -> int:
        return len(self._items)


class BoxMemory:
    """Conversation turns kept per (box, session).

    `session_id` alone is not a scope: re-opening the same session id after
    switching boxes must not answer from the previous box's history.
    """

    def __init__(self, *, max_turns: int = 40) -> None:
        self._turns: dict[str, list[dict[str, Any]]] = {}
        self._max_turns = max_turns
        self.rejected = 0

    def append(self, context: BoxContext, session_id: str, role: str, content: str) -> None:
        scope = context.memory_scope(session_id)
        turns = self._turns.setdefault(scope, [])
        turns.append({"role": role, "content": content, "box_id": context.box_id})
        del turns[: max(0, len(turns) - self._max_turns)]

    def turns(self, context: BoxContext, session_id: str) -> list[dict[str, Any]]:
        return list(self._turns.get(context.memory_scope(session_id), []))

    def sessions(self) -> list[str]:
        return sorted(self._turns)

    def forget_box(self, box_id: str) -> int:
        doomed = [scope for scope in self._turns if scope.split("\x1f", 1)[0] == box_id]
        for scope in doomed:
            del self._turns[scope]
        return len(doomed)

    def __len__(self) -> int:
        return sum(len(turns) for turns in self._turns.values())


def build_agent_context(
    context: BoxContext,
    index: Any,
    question: str,
    *,
    limit: int = 5,
    source_types: Any = None,
    memory: BoxMemory | None = None,
    session_id: str | None = None,
) -> BoxContextPack:
    """Assemble the evidence an agent may see; empty means "no evidence here".

    An empty pack is a real answer, not an error: the caller says the box holds
    too little material (rule 5) instead of widening the search.
    """

    pack = agent_context(context, index, question, limit=limit, source_types=source_types)
    return BoxContextPack(
        box_id=context.box_id,
        query=question,
        snippets=[
            ContextSnippet(
                evidence_id=item["evidence_id"],
                box_id=context.box_id,
                source_type=item["source_type"],
                source_id=item["source_id"],
                paper_id=item["paper_id"],
                text=item["text"],
                locator=item["locator"],
            )
            for item in pack["snippets"]
        ],
        history=memory.turns(context, session_id) if memory and session_id else [],
    )


def check_answer_evidence(
    context: BoxContext, index: Any, evidence_ids: Any
) -> tuple[list[Any], list[str]]:
    """Split a draft answer's evidence ids into this box's and the rest.

    Returns ``(records, foreign_ids)``. `foreign_ids` is never empty by accident:
    an id the box does not hold — including one that exists in another box — is
    reported the same way, and a draft citing it must not be served
    (`ANSWER_EVIDENCE_OUT_OF_BOX`).
    """

    kept: list[Any] = []
    foreign: list[str] = []
    for evidence_id in evidence_ids or []:
        record = index.find(context.box_id, str(evidence_id))
        if record is None:
            foreign.append(str(evidence_id))
        else:
            kept.append(record)
    return kept, foreign


def evidence_gate_error(context: BoxContext, foreign_ids: list[str]) -> ErrorInfo | None:
    """The `ErrorInfo` for a draft that quoted another box, or `None` if it passed."""

    if not foreign_ids:
        return None
    return BoxScopeError(
        ANSWER_EVIDENCE_OUT_OF_BOX,
        details={
            "box_id": context.box_id,
            "foreign_count": len(foreign_ids),
            "evidence_ids": [str(item)[:80] for item in foreign_ids[:5]],
        },
    ).error_info


def cache_scope_error(expected: str, actual: str) -> BoxScopeError:
    """Raised by callers that stored a scope with a result and read it back under another."""

    return BoxScopeError(
        SCOPE_MISMATCH,
        details={"expected_box_id": expected, "actual_box_id": actual},
    )
