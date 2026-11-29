"""The only door from a question to material: task 4.2's `retrieve()`.

Answers are built from what the box's retrieval returned for *this* question, so
"复用任务 4.2 的检索结果" is a property of the code and not of the prompt — there is no
path in this package that walks a store and picks spans by hand, and no whole-
library read. `retrieve()` already refuses a request without a valid box scope,
applies the relevance floor, and re-verifies provenance on the way out; this module
only reshapes its items into the one thing the answer gate needs: a citable unit
whose text is what the box actually stores.

    items -> citable units
    -----------------------------------------------
    paper span      -> the span itself (`evidence_id` = span id)
    experiment card -> one unit per supporting span in `evidence_refs`, because a
                       card value must be cited with the evidence behind *that
                       field*, not with the card as a generic source
    note            -> the note paragraph, citable through `SourceRef`

`RetrievedSource.score` is 4.2's ranking score (0-1) and is reported verbatim; it
is a comparison between candidates, never a confidence in a statement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol, Sequence

from labbox.experiments.provenance import reader_url
from labbox.notes.models import Note
from labbox.parsing.models import ErrorInfo, ProcessingStatus
from labbox.parsing.store import PaperStore
from labbox.retrieval import retrieve
from labbox.retrieval.config import SOURCE_EXPERIMENT, SOURCE_NOTE, SOURCE_PAPER
from labbox.retrieval.models import RetrievalResult, RetrievedItem

from .models import SOURCE_PAPER_SPAN


@dataclass
class ResolvedSource:
    """One box material, read back out of the store that owns it.

    The citation gate works on this rather than on the retrieval item: an item is
    whatever the index said, whereas this is what the box holds right now — text
    included, which is what a `quote` has to match.
    """

    source_type: str
    source_id: str
    box_id: str
    text: str
    label: str | None = None
    locator: str | None = None
    url: str | None = None
    paper_id: str | None = None
    section: str | None = None
    page_start: int | None = None
    paragraph_index: int | None = None


@dataclass
class CardRef:
    """The card field a span-derived citation was reached through."""

    experiment_info_id: str
    field_key: str
    field_label: str | None = None
    experiment_name: str | None = None

    def locator(self) -> str:
        head = self.experiment_name or self.experiment_info_id[:8]
        return f"{head} · {self.field_label or self.field_key}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "experiment_info_id": self.experiment_info_id,
            "field_key": self.field_key,
            "field_label": self.field_label,
            "experiment_name": self.experiment_name,
        }


@dataclass
class RetrievedSource:
    """One citable unit, normalised across the source types 4.2 returns."""

    source_type: str
    source_id: str
    box_id: str
    text: str
    matched_terms: list[str] = field(default_factory=list)
    score: float | None = None
    paper_id: str | None = None
    label: str | None = None
    locator: str | None = None
    url: str | None = None
    section: str | None = None
    page_start: int | None = None
    paragraph_index: int | None = None
    snippet: str = ""
    alt_text: str | None = None
    match_channel: str = "original"
    card: CardRef | None = None

    @property
    def citation_key(self) -> tuple[str, str]:
        return (self.source_type, self.source_id)

    @property
    def is_paper_backed(self) -> bool:
        return self.source_type == SOURCE_PAPER_SPAN and bool(self.paper_id)

    def to_dict(self) -> dict[str, object]:
        return {
            "source_type": self.source_type,
            "source_id": self.source_id,
            "box_id": self.box_id,
            "paper_id": self.paper_id,
            "label": self.label,
            "locator": self.locator,
            "url": self.url,
            "page_start": self.page_start,
            "paragraph_index": self.paragraph_index,
            "score": self.score,
            "match_channel": self.match_channel,
            "matched_terms": list(self.matched_terms),
            "text": self.text,
            "card": self.card.to_dict() if self.card else None,
        }


@dataclass
class RetrievalBundle:
    """One 4.2 run, in the shape the answer service consumes.

    `status`/`error` are passed through untouched: "the box holds nothing relevant
    enough to quote" and "the search did not run" stay two different answers, and
    the second one must not be rendered as an empty response.
    """

    box_id: str
    question: str
    sources: list[RetrievedSource] = field(default_factory=list)
    status: ProcessingStatus = ProcessingStatus.COMPLETED
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None
    request_scope: dict[str, Any] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    dropped_records: list[dict[str, Any]] = field(default_factory=list)
    min_relevance: float = 0.0
    result: RetrievalResult | None = None

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED or self.error is not None

    @property
    def has_evidence(self) -> bool:
        return bool(self.sources)

    def paper_titles(self) -> dict[str, str]:
        titles: dict[str, str] = {}
        for source in self.sources:
            if source.paper_id and source.label:
                titles.setdefault(source.paper_id, source.label)
        return titles


class AnswerRetrieval(Protocol):
    """Anything that can answer "what in this box is relevant to this question"."""

    def fetch(
        self, *, box_id: str, question: str, user_id: str | None = None, limit: int | None = None
    ) -> RetrievalBundle:
        ...


class SourceResolver(Protocol):
    """Reads one source type back out of the store that owns it."""

    source_type: str

    def resolve(self, source_id: str, *, box_id: str) -> ResolvedSource | None:
        ...


# --- items -> citable units --------------------------------------------------


def _span_source(item: RetrievedItem, prov: dict[str, Any], box_id: str) -> RetrievedSource:
    paper_id = prov.get("paper_id")
    evidence_id = item.source_object_id
    original = str(prov.get("original_text") or item.snippet or "")
    translated = prov.get("translated_quote") or prov.get("translated_text")
    return RetrievedSource(
        source_type=SOURCE_PAPER_SPAN,
        source_id=evidence_id,
        box_id=box_id,
        text=original,
        matched_terms=list(item.matched_terms),
        score=item.relevance,
        paper_id=paper_id,
        label=prov.get("paper_title"),
        locator=prov.get("locator"),
        url=reader_url(str(paper_id), evidence_id) if paper_id else None,
        section=prov.get("section"),
        page_start=_int(prov.get("page_start")),
        paragraph_index=_int(prov.get("paragraph_index")),
        snippet=item.snippet,
        alt_text=str(translated) if translated else None,
        match_channel=item.match_channel,
    )


def _card_sources(item: RetrievedItem, prov: dict[str, Any], box_id: str) -> list[RetrievedSource]:
    """A card field is citable through the spans that support *that field*."""

    card = CardRef(
        experiment_info_id=str(prov.get("experiment_info_id") or item.source_object_id),
        field_key=str(prov.get("field_key") or ""),
        field_label=prov.get("field_label"),
        experiment_name=prov.get("experiment_name"),
    )
    value = str(item.snippet or prov.get("raw_value") or "")
    out: list[RetrievedSource] = []
    for ref in prov.get("evidence_refs", []) or []:
        evidence_id = str(ref.get("evidence_id") or "")
        text = str(ref.get("text") or "")
        if not evidence_id or not text.strip():
            # Retrieval dropped unverifiable evidence before returning, so an empty
            # ref here means the card field has no quotable source at all.
            continue
        out.append(
            RetrievedSource(
                source_type=SOURCE_PAPER_SPAN,
                source_id=evidence_id,
                box_id=box_id,
                text=text,
                matched_terms=list(item.matched_terms),
                score=item.relevance,
                paper_id=ref.get("paper_id"),
                label=None,
                locator=ref.get("locator"),
                url=reader_url(str(ref.get("paper_id")), evidence_id)
                if ref.get("paper_id")
                else None,
                section=ref.get("section"),
                page_start=_int(ref.get("page_start")),
                paragraph_index=_int(ref.get("paragraph_index")),
                snippet=value,
                card=card,
            )
        )
    return out


def _note_source(item: RetrievedItem, prov: dict[str, Any], box_id: str) -> RetrievedSource:
    note_id = str(prov.get("note_id") or item.source_object_id)
    paragraph = _int(prov.get("paragraph_index"))
    return RetrievedSource(
        source_type=SOURCE_NOTE,
        source_id=note_id,
        box_id=box_id,
        # `NoteResolver` replaces this with the stored note body; the item's own
        # paragraph is only a preview of it.
        text=str(item.snippet or ""),
        matched_terms=list(item.matched_terms),
        score=item.relevance,
        label=prov.get("note_title") or "未命名笔记",
        locator=_note_locator(prov.get("note_title"), paragraph, note_id),
        paragraph_index=paragraph,
        snippet=item.snippet,
        match_channel=item.match_channel,
    )


def _note_locator(title: Any, paragraph_index: int | None, note_id: str) -> str:
    head = str(title).strip() if title else f"笔记 {note_id[:8]}"
    if paragraph_index is None:
        return f"{head} · 标题" if title else "笔记标题"
    return f"{head} · 第 {paragraph_index + 1} 段"


def _int(value: Any) -> int | None:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def sources_for_item(item: RetrievedItem, *, box_id: str) -> list[RetrievedSource]:
    """One item -> the units that may be quoted and cited from it."""

    prov = dict(item.provenance or {})
    if item.box_id != box_id:
        # Cannot happen through `retrieve()`; kept because a caller can inject its own
        # seam, and a unit from another box must never reach a prompt.
        return []
    if item.source_type == SOURCE_PAPER:
        return [_span_source(item, prov, box_id)]
    if item.source_type == SOURCE_EXPERIMENT:
        return _card_sources(item, prov, box_id)
    if item.source_type == SOURCE_NOTE:
        return [_note_source(item, prov, box_id)]
    return []


class RetrievalBridge:
    """Task 4.2 as the QA seam: one `retrieve()` call per question, nothing else.

    The stores are handed to 4.2 and are never read here for candidates, so the
    answer cannot see material the search did not endorse. `papers`/`cards`/`notes`
    are the store objects (or any mapping) 4.2 knows how to iterate.
    """

    def __init__(
        self,
        *,
        papers: Any | None = None,
        cards: Any | None = None,
        notes: Any | None = None,
        registry: Any | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.papers = papers
        self.cards = cards
        self.notes = notes
        self.registry = registry
        self.config = dict(config or {})
        self.calls: list[tuple[str, str]] = []

    def fetch(
        self, *, box_id: str, question: str, user_id: str | None = None, limit: int | None = None
    ) -> RetrievalBundle:
        self.calls.append((box_id, question))
        config = dict(self.config)
        if limit is not None:
            config["limit"] = limit
        result = retrieve(
            box_id=box_id,
            question=question,
            papers=self.papers,
            cards=self.cards,
            notes=self.notes,
            user_id=user_id,
            registry=self.registry,
            config=config or None,
        )
        sources: list[RetrievedSource] = []
        seen: dict[tuple[str, str], int] = {}
        unknown: set[str] = set()
        unquotable = 0
        for item in result.items:
            units = sources_for_item(item, box_id=result.box_id)
            for source in units:
                key = source.citation_key
                if key not in seen:
                    seen[key] = len(sources)
                    sources.append(source)
                elif source.card is not None and sources[seen[key]].card is None:
                    # A card field is recalled through the span behind it, so the same
                    # citation key can arrive twice. The field-level unit wins: same
                    # words, but the provenance names the field instead of the paper.
                    sources[seen[key]] = source
            if units:
                continue
            if item.source_type in (SOURCE_PAPER, SOURCE_EXPERIMENT, SOURCE_NOTE):
                unquotable += 1
            else:
                unknown.add(item.source_type)
        warnings = list(result.warnings)
        if unquotable:
            warnings.append(
                f"{unquotable} 条检索结果里没有可逐字引用的原文，未作为依据。"
            )
        if unknown:
            warnings.append(
                f"检索返回了 {len(unknown)} 种无法引用的来源类型，已忽略："
                + "、".join(sorted(unknown))
            )
        return RetrievalBundle(
            box_id=result.box_id,
            question=result.question,
            sources=sources,
            status=result.status,
            warnings=warnings,
            error=result.error,
            request_scope=dict(result.request_scope),
            counts=dict(result.counts),
            dropped_records=list(result.dropped_records),
            min_relevance=result.min_relevance,
            result=result,
        )


# --- resolvers ---------------------------------------------------------------


class PaperSpanResolver:
    """`evidence_id` -> the span this box holds, or nothing."""

    source_type = SOURCE_PAPER_SPAN

    def __init__(self, store: PaperStore) -> None:
        self.store = store

    def resolve(self, source_id: str, *, box_id: str) -> ResolvedSource | None:
        span = self.store.span_in_box(source_id, box_id)
        if span is None or span.box_id != box_id:
            return None
        paper = self.store.paper_in_box(span.paper_id, box_id)
        if paper is None or paper.box_id != box_id:
            # A span whose paper left the box is not quotable evidence for this box.
            return None
        return ResolvedSource(
            source_type=SOURCE_PAPER_SPAN,
            source_id=span.id,
            box_id=box_id,
            text=span.text,
            label=paper.title or None,
            locator=_span_locator(span),
            url=reader_url(span.paper_id, span.id),
            paper_id=span.paper_id,
            section=span.section,
            page_start=span.page_start,
            paragraph_index=span.paragraph_index,
        )


def _span_locator(span: Any) -> str:
    if getattr(span, "page_start", None) is not None:
        page_end = getattr(span, "page_end", None)
        if page_end not in (None, span.page_start):
            return f"第 {span.page_start}-{page_end} 页"
        return f"第 {span.page_start} 页"
    if getattr(span, "paragraph_index", None) is not None:
        return f"段落 {span.paragraph_index}"
    return "位置未知"


class NoteResolver:
    """`note_id` -> the note body, refused outright for another box."""

    source_type = SOURCE_NOTE

    def __init__(self, notes: Any) -> None:
        self.notes = notes

    def _get(self, source_id: str, box_id: str) -> Note | None:
        listing = getattr(self.notes, "list", None)
        if listing is not None and callable(getattr(self.notes, "get", None)):
            return self.notes.get(source_id, box_id)  # a NoteStore-like box-scoped store
        for note in self.notes or ():
            if getattr(note, "id", None) == source_id:
                return note
        return None

    def resolve(self, source_id: str, *, box_id: str) -> ResolvedSource | None:
        note = self._get(source_id, box_id)
        if note is None or note.box_id != box_id:
            return None
        return ResolvedSource(
            source_type=SOURCE_NOTE,
            source_id=note.id,
            box_id=box_id,
            text=note.content,
            label=note.title or "未命名笔记",
            # The paragraph the search matched is the locator a reader needs, and it
            # only exists on the retrieval side, so the stored record stays silent and
            # `_citation_ref` falls back to it.
            locator=None,
            paragraph_index=None,
        )


def resolver_for(source_type: str, resolvers: Iterable[SourceResolver]) -> SourceResolver | None:
    for resolver in resolvers:
        if getattr(resolver, "source_type", None) == source_type:
            return resolver
    return None


def default_resolvers(
    store: PaperStore | None = None, notes: Sequence[Note] | Any | None = None
) -> list[SourceResolver]:
    out: list[SourceResolver] = []
    if store is not None:
        out.append(PaperSpanResolver(store))
    if notes is not None:
        out.append(NoteResolver(notes))
    return out


def build_default_bridge(
    store: PaperStore | None = None,
    *,
    notes: Any | None = None,
    cards: Any | None = None,
    registry: Any | None = None,
    config: dict[str, Any] | None = None,
) -> tuple[RetrievalBridge, list[SourceResolver]]:
    """The one-call wiring for callers that do not inject their own seam."""

    bridge = RetrievalBridge(papers=store, cards=cards, notes=notes, registry=registry, config=config)
    return bridge, default_resolvers(store, notes)


__all__ = [
    "AnswerRetrieval",
    "CardRef",
    "NoteResolver",
    "PaperSpanResolver",
    "RetrievalBridge",
    "RetrievalBundle",
    "RetrievedSource",
    "ResolvedSource",
    "SourceResolver",
    "build_default_bridge",
    "default_resolvers",
    "resolver_for",
    "sources_for_item",
]
