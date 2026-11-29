"""What one retrieval run returns, in the shape contract section 10 expects.

Two decisions are baked into these objects, because they are the ones member A
and the Agent layer will otherwise get wrong:

* **`results` is the evidence boundary.** An item is in `results` only if it
  passed the relevance floor *and* its provenance was verified inside this box.
  Weakly related candidates are counted, never returned, so an answer context
  cannot quietly include a fragment the search did not endorse.
* **"nothing matched" and "search broken" are different responses.** An empty
  `results` with `processing_status=completed` means the box holds nothing
  relevant enough to quote; `failed` with an `error` means the search did not
  produce an answerable result at all. Both cannot be told apart by an empty list
  alone, which is why `has_sufficient_evidence` and `no_evidence_reason` are
  explicit fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from labbox.parsing.models import ErrorInfo, ProcessingStatus, async_response, new_id, utc_now

from .config import NO_EVIDENCE_MESSAGE, SOURCE_EXPERIMENT, SOURCE_PAPER, SCORE_SEMANTICS

MATCH_ORIGINAL = "original"
MATCH_TRANSLATED = "translated"
# A card field whose match came from the paper span it cites, not from its own
# stored value — reported separately so no screen can present it as "the card said".
MATCH_EVIDENCE = "evidence_text"

_TRANSLATED_LABEL = "译文匹配（非论文原文，出处仍为同一证据片段）"
_MATCH_LABELS = {
    MATCH_ORIGINAL: "原文匹配",
    MATCH_TRANSLATED: _TRANSLATED_LABEL,
    MATCH_EVIDENCE: "命中该字段引用的论文片段，非卡片字段本身的文字",
}


def match_label(channel: str) -> str:
    """What a screen must print next to the snippet for this match channel."""

    return _MATCH_LABELS.get(channel, channel or "匹配方式未知")

_CITABLE_SOURCES = (SOURCE_PAPER, SOURCE_EXPERIMENT)


@dataclass
class RetrievedItem:
    """A verified result plus the pointer back to wherever it came from."""

    box_id: str
    source_type: str
    source_object_id: str
    relevance: float
    snippet: str
    provenance: dict[str, Any]
    evidence_ids: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    match_channel: str = MATCH_ORIGINAL

    @property
    def is_paper_evidence(self) -> bool:
        return self.source_type == SOURCE_PAPER

    @property
    def locator(self) -> str:
        return str(self.provenance.get("locator") or "")

    def to_dict(self) -> dict[str, Any]:
        """Common provenance fields first, so the UI can switch on them blindly."""

        return {
            "box_id": self.box_id,
            "source_type": self.source_type,
            "source_object_id": self.source_object_id,
            "relevance": round(self.relevance, 3),
            "match_channel": self.match_channel,
            "matched_terms": list(self.matched_terms),
            "snippet": self.snippet,
            "evidence_ids": list(self.evidence_ids),
            "provenance": dict(self.provenance),
        }


@dataclass
class RetrievalResult:
    """The whole run: scope, results, and what had to be excluded to get there."""

    status: ProcessingStatus
    box_id: str
    question: str
    items: list[RetrievedItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None
    request_scope: dict[str, Any] = field(default_factory=dict)
    sources_searched: list[str] = field(default_factory=list)
    sources_unavailable: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    dropped_records: list[dict[str, Any]] = field(default_factory=list)
    min_relevance: float = 0.0
    config: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    @property
    def has_sufficient_evidence(self) -> bool:
        return bool(self.items)

    @property
    def no_evidence_reason(self) -> str | None:
        if self.failed or self.items:
            return None
        return NO_EVIDENCE_MESSAGE

    @property
    def citations(self) -> list[dict[str, Any]]:
        """Contract `Citation` entries, in result order, de-duplicated by evidence.

        Only paper-backed results produce one: a card field quotes the span its
        `evidence_ids` name, and a span quotes itself. A note is the user's own
        text — it stays in `results` with `note_id` and its paragraph number, and
        must not be presented as a paper citation.
        """

        seen: dict[str, dict[str, Any]] = {}
        for item in self.items:
            if item.source_type not in _CITABLE_SOURCES:
                continue
            for quote_source in _citation_sources(item):
                evidence_id = quote_source.get("evidence_id")
                if not evidence_id or evidence_id in seen:
                    continue
                seen[evidence_id] = {
                    "evidence_id": evidence_id,
                    "paper_id": quote_source.get("paper_id"),
                    "quote": quote_source.get("quote") or "",
                    "page_start": quote_source.get("page_start"),
                    "relevance": round(item.relevance, 3),
                }
        return list(seen.values())

    def to_payload(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "question": self.question,
            "schema_version": "1.0",
            "request_scope": dict(self.request_scope),
            "has_sufficient_evidence": self.has_sufficient_evidence,
            "no_evidence_reason": self.no_evidence_reason,
            "results": [item.to_dict() for item in self.items],
            "citations": self.citations,
            "sources_searched": list(self.sources_searched),
            "sources_unavailable": list(self.sources_unavailable),
            "counts": dict(self.counts),
            "dropped_records": list(self.dropped_records),
            "relevance_policy": {
                "min_relevance": round(self.min_relevance, 3),
                "scale": "0-1 ranking score",
                "meaning": SCORE_SEMANTICS,
            },
            "config": dict(self.config),
            "created_at": self.created_at,
        }

    def to_response(self, *, request_id: str | None = None) -> dict[str, Any]:
        """Contract section 10 envelope: request_id / processing_status / data / warnings / error."""

        return async_response(self, request_id=request_id or new_id())

    def to_dict(self) -> dict[str, Any]:
        return self.to_response()

    @classmethod
    def failure(
        cls,
        *,
        box_id: str,
        question: str,
        error: ErrorInfo,
        request_scope: dict[str, Any] | None = None,
        warnings: Iterable[str] = (),
        min_relevance: float = 0.0,
    ) -> "RetrievalResult":
        """A run that produced nothing usable, reported as `failed`, never as an empty success."""

        return cls(
            status=ProcessingStatus.FAILED,
            box_id=box_id,
            question=question,
            error=error,
            request_scope=dict(request_scope or {}),
            warnings=list(warnings),
            min_relevance=min_relevance,
        )


def _citation_sources(item: RetrievedItem) -> list[dict[str, Any]]:
    """The spans this result can stand behind, using only stored locator fields."""

    provenance = item.provenance
    if item.source_type == SOURCE_PAPER:
        return [
            {
                "evidence_id": item.source_object_id,
                "paper_id": provenance.get("paper_id"),
                "quote": provenance.get("original_text") or item.snippet,
                "page_start": provenance.get("page_start"),
            }
        ]
    return [
        {
            "evidence_id": ref.get("evidence_id"),
            "paper_id": ref.get("paper_id"),
            "quote": ref.get("text") or "",
            "page_start": ref.get("page_start"),
        }
        for ref in provenance.get("evidence_refs", [])
    ]


__all__ = ["MATCH_ORIGINAL", "MATCH_TRANSLATED", "RetrievalResult", "RetrievedItem"]
