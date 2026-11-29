"""The retrieval pipeline: scope check, recall, rank, threshold, verify, return.

The order of the steps is the security property. Box scope is resolved before any
store is read, recall is scoped per source, and provenance is checked again after
ranking and again on the way out — because a result that reaches the answer
context is the one place a mistake stops being invisible.

    from labbox.retrieval import retrieve

    result = retrieve(
        box_id=box_id, question="生物炭在 25 °C 下的平衡吸附量是多少？",
        papers=paper_store, cards=experiment_store, notes=note_store,
        user_id=user_id, registry=registry,
    )
    response = result.to_response()

`retrieve` never raises for a bad request: a missing box scope, an empty question
or an unreadable index all come back as `processing_status=failed` plus an
`error.code`, which is what the UI needs in order not to render a failure as "no
results".
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence

from labbox.parsing.models import ProcessingStatus
from labbox.parsing.search import normalize_text, tokenize

from .catalog import (
    SOURCE_LABELS,
    EvidenceIndex,
    RecallBatch,
    RecallCatalog,
    RecallDoc,
    quote_snippet,
)
from .config import RetrievalConfig, RetrievalConfigError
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
from .scoring import BoxScorer
from .scope import (
    CROSS_BOX_REFERENCE,
    INDEX_SOURCE_MISSING,
    BoxContext,
    BoxScopeError,
    describe_code,
    open_box,
)

_SIMILARITY_JACCARD = 0.8
_SHORT_QUOTE_CHARS = 220


def retrieve(
    *,
    box_id: object,
    question: object,
    papers: Any | None = None,
    cards: Any | None = None,
    notes: Any | None = None,
    user_id: object = None,
    registry: Any | None = None,
    config: RetrievalConfig | Mapping[str, Any] | None = None,
) -> RetrievalResult:
    """Search one project box for material that can be quoted with its source."""

    text = question.strip() if isinstance(question, str) else ""
    echo_box = box_id.strip() if isinstance(box_id, str) else ""

    try:
        cfg = _resolve_config(config)
    except RetrievalConfigError as exc:
        return RetrievalResult.failure(
            box_id=echo_box,
            question=text,
            error=RetrievalError(RETRIEVAL_CONFIG_INVALID, message=str(exc)).error_info,
        )

    try:
        context = open_box(box_id, user_id=user_id, registry=registry)
    except BoxScopeError as exc:
        return RetrievalResult.failure(
            box_id=echo_box,
            question=text,
            error=exc.error_info,
            min_relevance=cfg.min_relevance,
        )

    if not text or not tokenize(text):
        # Punctuation is not a question: without a single searchable token the run
        # can only answer "nothing matched", which would read as an empty box
        # rather than as a request that could not be parsed.
        return RetrievalResult.failure(
            box_id=context.box_id,
            question=text,
            error=RetrievalError(
                RETRIEVAL_EMPTY_QUERY,
                details={"reason": "no_searchable_terms"} if text else None,
            ).error_info,
            request_scope=context.to_dict(),
            min_relevance=cfg.min_relevance,
        )

    batch = RecallCatalog(
        context,
        papers=papers,
        cards=cards,
        notes=notes,
        sources=cfg.sources,
    ).recall()

    if not batch.searched:
        return RetrievalResult.failure(
            box_id=context.box_id,
            question=text,
            error=RetrievalError(
                RETRIEVAL_SOURCE_UNAVAILABLE,
                details={
                    "sources_requested": list(cfg.sources),
                    "sources_unavailable": [failure.to_dict() for failure in batch.unavailable],
                },
            ).error_info,
            request_scope=context.to_dict(),
            warnings=_source_warnings(batch),
            min_relevance=cfg.min_relevance,
        )

    scored = _score(batch.docs, text)
    above_threshold, below_count = _apply_threshold(scored, cfg.min_relevance)
    pool = _cap_per_source(above_threshold, cfg.per_source_limit)
    # Equal relevance keeps recall order (stable sort), which is the order the box
    # lists its material — deterministic, and identical to what a reader would call
    # "the first paragraph". Sorting ties by id would make it arbitrary.
    ranked, deduped = _dedupe(sorted(pool, key=lambda doc: (-doc.relevance, doc.location)))
    verified, late_dropped = _verify_provenance(ranked[: cfg.limit], context, batch.evidence)

    items = [_to_item(doc, text) for doc in verified]
    warnings = _warnings(batch, late_dropped)
    status = (
        ProcessingStatus.PARTIAL
        if (batch.unavailable or batch.report.dropped or late_dropped)
        else ProcessingStatus.COMPLETED
    )

    return RetrievalResult(
        status=status,
        box_id=context.box_id,
        question=text,
        items=items,
        warnings=warnings,
        request_scope=context.to_dict(),
        sources_searched=list(batch.searched),
        sources_unavailable=[failure.to_dict() for failure in batch.unavailable],
        counts={
            "recalled": len(batch.docs),
            "scored": len(scored),
            "below_threshold": below_count,
            "deduped": deduped,
            "dropped_by_index": len(batch.report.dropped),
            "returned": len(items),
            "returned_by_source": dict(Counter(item.source_type for item in items)),
            "records_seen": dict(batch.report.seen),
        },
        dropped_records=[record.to_dict() for record in batch.report.dropped]
        + [record for record in late_dropped],
        min_relevance=cfg.min_relevance,
        config=cfg.to_dict(),
    )


def retrieve_response(**kwargs: Any) -> dict[str, Any]:
    """Same as :func:`retrieve`, straight to the contract section 10 envelope."""

    request_id = kwargs.pop("request_id", None)
    return retrieve(**kwargs).to_response(request_id=request_id)


def _resolve_config(config: RetrievalConfig | Mapping[str, Any] | None) -> RetrievalConfig:
    if config is None:
        return RetrievalConfig()
    if isinstance(config, RetrievalConfig):
        return config
    return RetrievalConfig.from_request(config)


def _score(docs: list[RecallDoc], query: str) -> list[RecallDoc]:
    """Score each candidate against every text it legitimately owns; keep the best.

    Three channels, all compared on the same scale so one threshold filters them:

    * `original` — the stored words themselves (span text, card field value, note paragraph).
    * `translated` — the span's translation, when the box has one.
    * `evidence_text` — a card field's own cited spans, which is what a Chinese
      question matches when the field is stored under its canonical English name.

    A channel may only use text this box already resolved during recall: the
    evidence text comes from :class:`EvidenceIndex`, never from a lookup by id.
    """

    corpus = [doc.searchable for doc in docs]
    corpus += [doc.translated_searchable for doc in docs if doc.translated_searchable]
    corpus += [doc.evidence_searchable for doc in docs if doc.evidence_searchable]
    scorer = BoxScorer(query, corpus)
    scored: list[RecallDoc] = []
    for doc in docs:
        best = scorer.score(doc.searchable, field_name_text=doc.field_name_text)
        channel = MATCH_ORIGINAL
        for text, name in (
            (doc.translated_searchable, MATCH_TRANSLATED),
            (doc.evidence_searchable, MATCH_EVIDENCE),
        ):
            if not text:
                continue
            candidate = scorer.score(text, field_name_text=doc.field_name_text)
            if candidate.relevance > best.relevance:
                best, channel = candidate, name
        doc.relevance = best.relevance
        doc.matched_terms = list(best.matched_terms)
        doc.match_channel = channel
        if doc.relevance > 0.0 and doc.matched_terms:
            scored.append(doc)
    return scored


def _apply_threshold(docs: list[RecallDoc], min_relevance: float) -> tuple[list[RecallDoc], int]:
    """Split candidates into quotable and not.

    Below the floor a candidate is dropped *here*, before it can be ranked into
    somebody's answer context: a weakly related fragment is not evidence, and the
    count is reported so "the box looked empty" can be told apart from "the box
    is empty".
    """

    above = [doc for doc in docs if doc.relevance >= min_relevance]
    return above, len(docs) - len(above)


def _cap_per_source(docs: list[RecallDoc], per_source_limit: int) -> list[RecallDoc]:
    """Keep the best few per source type, so one long paper cannot fill the list."""

    kept: Counter[str] = Counter()
    pool: list[RecallDoc] = []
    for doc in docs:
        if kept[doc.source_type] >= per_source_limit:
            continue
        kept[doc.source_type] += 1
        pool.append(doc)
    return pool


def _dedupe(ordered: list[RecallDoc]) -> tuple[list[RecallDoc], int]:
    """Collapse repeated or overlapping fragments of the same source object.

    Candidates are compared only inside one underlying document: two different
    papers quoting the same sentence are two sources, and merging them would erase
    that fact. Two span ids holding the same paragraph are one fragment the parser
    split twice, and returning both would double its weight in the ranking.
    """

    kept: list[RecallDoc] = []
    merged = 0
    for doc in ordered:
        duplicate_of = next(
            (
                other
                for other in kept
                if other.source_type == doc.source_type
                and other.dedupe_group == doc.dedupe_group
                and _texts_overlap(other.quoted_text, doc.quoted_text)
            ),
            None,
        )
        if duplicate_of is None:
            kept.append(doc)
        else:
            merged += 1
    return kept, merged


def _texts_overlap(first: str, second: str) -> bool:
    a = normalize_text(first).replace(" ", "")
    b = normalize_text(second).replace(" ", "")
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    tokens_a = set(tokenize(first))
    tokens_b = set(tokenize(second))
    union = tokens_a | tokens_b
    if not union:
        return False
    return len(tokens_a & tokens_b) / len(union) >= _SIMILARITY_JACCARD


def _verify_provenance(
    docs: Sequence[RecallDoc], context: BoxContext, evidence: EvidenceIndex
) -> tuple[list[RecallDoc], list[dict[str, Any]]]:
    """Last gate before a candidate becomes a result: scope, source id, evidence ids.

    Recall already checked these, and this check is not redundant — it is the one
    that runs after ranking and immediately before the result is handed to the
    caller, which is where a stale box scope or an unresolved citation still has a
    chance to be caught.
    """

    kept: list[RecallDoc] = []
    dropped: list[dict[str, Any]] = []
    for doc in docs:
        if doc.box_id != context.box_id:
            dropped.append(
                {
                    "source_type": doc.source_type,
                    "object_id": doc.source_object_id,
                    "object_type": "recalled_candidate",
                    "code": CROSS_BOX_REFERENCE,
                    "message": describe_code(CROSS_BOX_REFERENCE),
                }
            )
            continue
        unresolved = [eid for eid in doc.evidence_ids if evidence.resolve(eid) is None]
        if unresolved:
            dropped.append(
                {
                    "source_type": doc.source_type,
                    "object_id": doc.source_object_id,
                    "object_type": "recalled_candidate",
                    "code": INDEX_SOURCE_MISSING,
                    "message": describe_code(INDEX_SOURCE_MISSING),
                    "details": {"evidence_ids": unresolved},
                }
            )
            continue
        kept.append(doc)
    return kept, dropped


def _to_item(doc: RecallDoc, query: str) -> RetrievedItem:
    provenance = dict(doc.provenance)
    provenance["match_label"] = match_label(doc.match_channel)
    if doc.match_channel == MATCH_TRANSLATED:
        translated_text = doc.translated_searchable or provenance.get("translated_text") or ""
        snippet = _quote(translated_text, doc, query)
        provenance["translated_quote"] = translated_text
        # The link back to the original stays on the result: a translated match is
        # quoted through the same `evidence_id`, page and paragraph as its source.
        provenance["original_text_quote"] = _quote(doc.quoted_text, doc, query)
    elif doc.match_channel == MATCH_EVIDENCE:
        # The card field is the source; the words that matched are its own cited
        # span, so the result says which span and where it is. Nothing about the
        # field's stored value is rewritten here.
        snippet = _quote(doc.quoted_text, doc, query)
        matched = _matched_ref(provenance.get("evidence_refs") or [], doc.matched_terms)
        if matched:
            provenance["matched_evidence_id"] = matched.get("evidence_id")
            provenance["matched_evidence_locator"] = matched.get("locator")
    else:
        snippet = _quote(doc.quoted_text, doc, query)
    return RetrievedItem(
        box_id=doc.box_id,
        source_type=doc.source_type,
        source_object_id=doc.source_object_id,
        relevance=doc.relevance,
        snippet=snippet,
        provenance=provenance,
        evidence_ids=list(doc.evidence_ids),
        matched_terms=list(doc.matched_terms),
        match_channel=doc.match_channel,
    )


def _matched_ref(refs: Sequence[Mapping[str, Any]], terms: Sequence[str]) -> dict[str, Any] | None:
    """Which cited span the winning match actually came from."""

    for ref in refs:
        text = normalize_text(str(ref.get("text") or ""))
        if any(term in text for term in terms):
            return dict(ref)
    return None


def _quote(text: str, doc: RecallDoc, query: str) -> str:
    """The stored words around the match, verbatim, or the whole text when short."""

    if not text:
        return ""
    if len(text) <= _SHORT_QUOTE_CHARS:
        return text
    phrase = normalize_text(query) if " " in query else ""
    return quote_snippet(text, doc.matched_terms, phrase)


def _source_warnings(batch: RecallBatch) -> list[str]:
    # The catalog's own messages already start with "<label>不可用："; prefixing them
    # again would print the same words twice ("笔记不可用：笔记不可用：…").
    out: list[str] = []
    for failure in batch.unavailable:
        prefix = f"{_label(failure.source_type)}不可用："
        message = str(failure.message or "")
        out.append(message if message.startswith(prefix) else prefix + message)
    return out


def _warnings(batch: RecallBatch, late_dropped: list[dict[str, Any]]) -> list[str]:
    """Every exclusion is stated out loud; a silent gap in coverage is a wrong answer."""

    warnings = _source_warnings(batch)
    by_code: Counter[tuple[str, str]] = Counter()
    for record in batch.report.dropped:
        by_code[(record.source_type, record.code)] += 1
    for (source_type, code), count in sorted(by_code.items()):
        message = next(
            (record.message for record in batch.report.dropped if record.code == code),
            "部分记录已排除。",
        )
        warnings.append(f"{_label(source_type)}：{code}，已排除 {count} 条记录。{message}")
    for record in late_dropped:
        warnings.append(
            f"{_label(str(record.get('source_type', '')))}：{record.get('code')}，"
            f"排序后仍有 {record.get('object_id')} 未通过出处核验，已丢弃。"
        )
    return warnings


def _label(source_type: str) -> str:
    return SOURCE_LABELS.get(source_type, source_type or "未知来源")


__all__ = ["retrieve", "retrieve_response"]
