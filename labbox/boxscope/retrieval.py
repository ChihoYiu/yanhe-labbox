"""Retrieval, citations and agent context inside one box (task 4.1).

Candidate recall happens on a single box partition: `BoxIndex.records()` returns
the requested partition, so nothing has to be filtered out after scoring, and a
better-matching document in another box cannot appear at any stage — including a
caller-supplied rerank. Object ids go through the same partition before their
content or metadata comes back, and an id from another box is refused with the
same error as an unknown id.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

from labbox.parsing.search import locator_for, rank_texts

from .context import BoxContext
from .errors import BoxScopeError, cross_box_reference
from .index import IndexRecord, SOURCE_TYPE_LABELS

NO_EVIDENCE_ANSWER = "当前课题盒子中没有找到足够的资料来回答这个问题，请在本盒子内补充论文或笔记后重试。"


@dataclass
class RetrievalHit:
    """A scored in-box record; `evidence_id` is citable exactly like an EvidenceSpan id."""

    evidence_id: str
    box_id: str
    source_type: str
    source_id: str
    paper_id: str | None
    source_title: str | None
    section: str | None
    page_start: int | None
    page_end: int | None
    paragraph_index: int | None
    text: str
    snippet: str
    score: float
    locator: str
    matched_terms: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "box_id": self.box_id,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "paper_id": self.paper_id,
            "source_title": self.source_title,
            "section": self.section,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "paragraph_index": self.paragraph_index,
            "locator": self.locator,
            "snippet": self.snippet,
            "text": self.text,
            "score": round(self.score, 3),
            "matched_terms": list(self.matched_terms),
        }

    def to_citation(self, relevance: float | None = None) -> dict[str, Any]:
        """Contract section 8 `Citation`, plus the source kind added by task 4.1."""

        return citation_of(self.evidence_id, self, relevance=relevance)


def citation_of(
    evidence_id: str, record: Any, *, relevance: float | None = None
) -> dict[str, Any]:
    """Build a `Citation` from anything that carries its source fields."""

    source_type = getattr(record, "source_type", "paper")
    return {
        "evidence_id": evidence_id,
        "source_type": source_type,
        "source_id": getattr(record, "source_id", None) or getattr(record, "paper_id", None),
        "paper_id": getattr(record, "paper_id", None),
        "quote": getattr(record, "text", ""),
        "page_start": getattr(record, "page_start", None),
        "relevance": round(relevance, 3) if isinstance(relevance, (int, float)) else None,
    }


def search(
    context: BoxContext,
    index: Any,
    *,
    query: str,
    limit: int = 10,
    source_types: Sequence[str] | None = None,
    rerank: Callable[[list[RetrievalHit]], list[RetrievalHit]] | None = None,
) -> list[RetrievalHit]:
    """Rank the box's own records against `query`.

    `source_types` narrows inside the box (papers only, notes only); it never
    widens the scope. `rerank` runs on already-scoped hits.
    """

    if limit <= 0:
        return []
    wanted_types = set(source_types) if source_types else None
    candidates = [
        record
        for record in index.records(context.box_id)
        if wanted_types is None or record.source_type in wanted_types
    ]
    hits = [_hit(context.box_id, *entry) for entry in rank_texts(candidates, query)]
    if rerank is not None:
        hits = list(rerank(hits))
    return hits[:limit]


def _hit(
    box_id: str, record: IndexRecord, score: float, matched: list[str], snippet: str
) -> RetrievalHit:
    return RetrievalHit(
        evidence_id=record.id,
        box_id=box_id,
        source_type=record.source_type,
        source_id=record.source_id,
        paper_id=record.paper_id,
        source_title=record.source_title,
        section=record.section,
        page_start=record.page_start,
        page_end=record.page_end,
        paragraph_index=record.paragraph_index,
        text=record.text,
        snippet=snippet,
        score=score,
        locator=locator_for(
            record.page_start,
            record.page_end,
            record.paragraph_index,
            kind=SOURCE_TYPE_LABELS.get(record.source_type, ""),
        ),
        matched_terms=matched,
    )


def get_record(context: BoxContext, index: Any, record_id: str) -> IndexRecord:
    """Read one index record by id, in this box only.

    A quarantined record reports its own integrity code so the UI can offer
    re-indexing instead of a misleading "not found".
    """

    record = index.find(context.box_id, record_id)
    if record is not None:
        return record
    quarantined = index.quarantine_of(record_id)
    if quarantined is not None:
        raise BoxScopeError(
            quarantined.reason_code,
            details={
                "object_id": record_id,
                "object_type": quarantined.object_type,
                "box_id": context.box_id,
            },
        )
    raise cross_box_reference("evidence_span", record_id)


def records_for_ids(
    context: BoxContext, index: Any, record_ids: Iterable[str]
) -> list[IndexRecord]:
    return [get_record(context, index, record_id) for record_id in record_ids]


def citations(
    context: BoxContext,
    index: Any,
    evidence_ids: Iterable[str],
    *,
    relevance: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Turn evidence ids into contract citations, refusing foreign ones."""

    table = relevance or {}
    return [
        citation_of(record.id, record, relevance=table.get(record.id))
        for record in records_for_ids(context, index, evidence_ids)
    ]


def agent_context(
    context: BoxContext,
    index: Any,
    query: str,
    *,
    limit: int = 5,
    source_types: Sequence[str] | None = None,
) -> dict[str, Any]:
    """The only material an agent may see: this box, this query, nothing else."""

    hits = search(context, index, query=query, limit=limit, source_types=source_types)
    snippets = [
        {
            "evidence_id": hit.evidence_id,
            "source_type": hit.source_type,
            "source_id": hit.source_id,
            "paper_id": hit.paper_id,
            "text": hit.text,
            "locator": hit.locator,
        }
        for hit in hits
    ]
    return {
        "box_id": context.box_id,
        "query": query,
        "snippets": snippets,
        "has_evidence": bool(snippets),
        "empty_message": NO_EVIDENCE_ANSWER,
    }
