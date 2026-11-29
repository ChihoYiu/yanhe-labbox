"""Recall: turn one box's material into candidates that carry their own provenance.

Three source types are read, and all of them are scoped to the request's `box_id`
at recall time rather than filtered after ranking — which is what task 4.2 asks
for: a candidate from another box must never reach the ranker, the deduper, the
answer context or the citation list.

* `paper_span`      — `EvidenceSpan` text, plus its translated text when present.
* `experiment_card` — one candidate per *field* of an `ExperimentInfo`, so a hit
  can say "条件·temperature = 25 °C" and cite only that field's `evidence_ids`.
* `note`            — one candidate per note paragraph, plus one for the title.

Card fields are read through :func:`read`, which accepts the contract dataclass
*or* the contract JSON. That is deliberate: `labbox.experiments` is task 3.7's
module and this package must keep importing while it is being edited, and the
names read here are the contract's (section 6), so both shapes behave the same.

Every record also has to prove where it came from before it becomes a candidate:
a missing `box_id`, a record belonging to another box, a span whose paper is not
in this box, or a card field citing an evidence id this box cannot resolve all
end the same way — the record is dropped and the reason is reported. Nothing is
patched in from another box to make the result list look longer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol, Sequence

from labbox.notes.models import note_paragraphs
from labbox.parsing.search import locator_for, normalize_text

from .config import SOURCE_EXPERIMENT, SOURCE_NOTE, SOURCE_PAPER
from .errors import RETRIEVAL_INDEX_TEXT_MISSING, RETRIEVAL_SOURCE_UNAVAILABLE
from .scope import (
    INDEX_BOX_MISMATCH,
    INDEX_RECORD_UNSCOPED,
    INDEX_SOURCE_MISSING,
    BoxContext,
    BoxScopeError,
    describe_code,
)

# Contract section 6 buckets. The Chinese labels only appear in retrieval output;
# `labbox.experiments.card` stays the display authority for card screens.
VALUE_BUCKETS: tuple[tuple[str, str], ...] = (
    ("materials", "材料"),
    ("methods", "方法"),
    ("variables", "变量"),
    ("conditions", "条件"),
    ("results", "结果"),
)
SCALAR_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "实验名称"),
    ("research_object", "研究对象"),
)
LIMITATIONS_LABEL = "局限"

POSITION_PAGE = "page"
POSITION_PARAGRAPH = "paragraph"
POSITION_FIELD = "field"
POSITION_NOTE_PARAGRAPH = "note_paragraph"
POSITION_NOTE_TITLE = "note_title"
POSITION_UNKNOWN = "unknown"

NOTE_TITLE_LOCATOR = "笔记标题"

_SNIPPET_RADIUS = 110

SOURCE_LABELS = {
    SOURCE_PAPER: "论文片段",
    SOURCE_EXPERIMENT: "实验卡片",
    SOURCE_NOTE: "笔记",
}


class SourceUnavailable(RuntimeError):
    """A source could not be read at all: no store wired in, or the store raised.

    Distinct from "this box holds nothing matching", which is a successful search
    with an empty result list. `code` lets member A's UI offer re-indexing instead
    of a plain retry.
    """

    def __init__(self, source_type: str, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.source_type = source_type
        self.code = code
        self.message = message
        self.retryable = retryable

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }


@dataclass
class DroppedRecord:
    """One record or field excluded because its provenance could not be verified."""

    source_type: str
    object_id: str
    object_type: str
    code: str
    message: str
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source_type": self.source_type,
            "object_id": self.object_id,
            "object_type": self.object_type,
            "code": self.code,
            "message": self.message,
        }
        if self.details:
            payload["details"] = dict(self.details)
        return payload


@dataclass
class RecallDoc:
    """A candidate, carrying everything needed to quote and locate it."""

    source_type: str
    box_id: str
    source_object_id: str
    searchable: str
    quoted_text: str
    provenance: dict[str, Any]
    evidence_ids: list[str] = field(default_factory=list)
    translated_searchable: str | None = None
    evidence_searchable: str | None = None
    field_name_text: str = ""
    paragraph_index: int | None = None
    page_start: int | None = None
    position_kind: str = POSITION_UNKNOWN
    relevance: float = 0.0
    matched_terms: list[str] = field(default_factory=list)
    match_channel: str = "original"

    @property
    def dedupe_group(self) -> str:
        """Candidates that describe the same underlying document.

        Two span ids holding the same paragraph are one fragment the parser split
        twice, so they merge; two papers quoting the same sentence are two sources
        and must stay apart. Card fields already group by card.
        """

        return str(self.paper_id or self.source_object_id)

    @property
    def paper_id(self) -> str | None:
        return self.provenance.get("paper_id")

    @property
    def location(self) -> tuple[int, int]:
        """Sort key: page first, then paragraph, so equal scores keep document order."""

        return (
            self.page_start if self.page_start is not None else 10**9,
            self.paragraph_index if self.paragraph_index is not None else -1,
        )


class PaperSource(Protocol):
    """What a paper index gives retrieval.

    Either `labbox.parsing.store.PaperStore` (`spans(box_id)` / `papers(box_id)`) or
    task 4.1's `BoxMaterial` (`list_spans(context)` / `list_papers(context)`);
    :func:`read_records` accepts both.
    """

    def spans(self, box_id: str) -> Sequence[Any]: ...

    def papers(self, box_id: str) -> Sequence[Any]: ...


class CardSource(Protocol):
    """What `labbox.experiments.store.ExperimentStore` gives retrieval."""

    def list(self, box_id: str) -> Sequence[Any]: ...


class NoteSource(Protocol):
    """What `labbox.notes.store.NoteStore` gives retrieval."""

    def list(self, box_id: str) -> Sequence[Any]: ...


def read(obj: Any, name: str, default: Any = None) -> Any:
    """Field of a dataclass or key of the contract JSON; `default` when absent or None."""

    if obj is None:
        return default
    value = obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)
    return default if value is None else value


def read_records(
    store: Any, context: BoxContext, *, plain: str, scoped: str
) -> list[Any]:
    """Call a store's box-scoped listing, whichever convention it speaks.

    `labbox.parsing`, `labbox.experiments` and `labbox.notes` take a `box_id`;
    task 4.1's `BoxMaterial` takes the `BoxContext` that was already access-checked.
    Retrieval is the layer that has to read both, and neither store should be
    reshaped for it. Either way the listing is scoped to this request's box, which
    is the property the recall stage depends on.
    """

    for name, argument in ((plain, context.box_id), (scoped, context)):
        method = getattr(store, name, None)
        if callable(method):
            return list(method(argument))
    raise AttributeError(f"{type(store).__name__} 没有 {plain}() 或 {scoped}()，无法按盒子读取")


def clean_box_id(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def quote_snippet(text: str, matched: Iterable[str], phrase: str = "") -> str:
    """A window of the stored text around the first real match.

    Only characters present in `text` appear in the output. An edge ellipsis means
    the window was cut, never that words were summarised away.
    """

    lowered = normalize_text(text)
    position = lowered.find(phrase) if phrase and " " in phrase else -1
    if position < 0:
        for term in sorted(set(matched), key=len, reverse=True):
            position = lowered.find(term)
            if position >= 0:
                break
    if position < 0:
        return text[: _SNIPPET_RADIUS * 2].strip()
    start = max(0, position - _SNIPPET_RADIUS)
    end = min(len(text), position + _SNIPPET_RADIUS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


@dataclass
class RecallReport:
    """What recall actually saw, so a thin result list can be explained.

    `seen` counts records read per source type, `dropped` says which were excluded
    and why. A partial run is decided from these two, never from the length of the
    result list.
    """

    # Integrity codes come from task 4.1: an unscoped record, a record whose box
    # disagrees with its own source object, and a record whose source cannot be
    # found are three different operator actions.
    UNSCOPED = INDEX_RECORD_UNSCOPED
    BOX_CONFLICT = INDEX_BOX_MISMATCH
    SOURCE_MISSING = INDEX_SOURCE_MISSING
    EVIDENCE_UNVERIFIABLE = INDEX_SOURCE_MISSING
    TEXT_MISSING = RETRIEVAL_INDEX_TEXT_MISSING

    seen: dict[str, int] = field(default_factory=dict)
    dropped: list[DroppedRecord] = field(default_factory=list)

    def count_seen(self, source_type: str) -> None:
        self.seen[source_type] = self.seen.get(source_type, 0) + 1

    def drop(
        self,
        source_type: str,
        object_id: str,
        object_type: str,
        code: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.dropped.append(
            DroppedRecord(
                source_type=source_type,
                object_id=object_id,
                object_type=object_type,
                code=code,
                message=describe_code(code),
                details=details,
            )
        )

    def summary(self) -> dict[str, Any]:
        return {
            "records_seen": dict(self.seen),
            "records_dropped": len(self.dropped),
            "drop_codes": sorted({record.code for record in self.dropped}),
        }


@dataclass
class EvidenceIndex:
    """This box's evidence spans and papers, addressable by id, for provenance checks.

    Built from the paper store of *this request's box* only, so a cited id either
    resolves here or does not resolve at all. There is no whole-library fallback:
    answering "this card cites span X" by reading another box's span would
    reintroduce exactly the leak the check exists to prevent.
    """

    context: BoxContext
    spans: dict[str, Any] = field(default_factory=dict)
    paper_ids: set[str] = field(default_factory=set)
    conflicted_span_ids: set[str] = field(default_factory=set)
    built: bool = False
    build_error: str | None = None

    @classmethod
    def build(cls, context: BoxContext, store: PaperSource | None) -> "EvidenceIndex":
        index = cls(context=context)
        if store is None:
            return index
        try:
            papers = read_records(store, context, plain="papers", scoped="list_papers")
            spans = read_records(store, context, plain="spans", scoped="list_spans")
        except Exception as exc:
            # Reported by the caller as a coverage gap; the index stays empty so no
            # citation can be "verified" against a half-read bucket.
            index.build_error = type(exc).__name__
            return index
        index.built = True
        titles: dict[str, Any] = {}
        for paper in papers:
            paper_id = str(read(paper, "id", ""))
            if paper_id:
                index.paper_ids.add(paper_id)
                titles[paper_id] = paper
        for span in spans:
            span_id = str(read(span, "id", ""))
            span_box = clean_box_id(read(span, "box_id"))
            paper_id = str(read(span, "paper_id", ""))
            if not span_id or not span_box:
                continue
            paper = titles.get(paper_id)
            if paper is not None and clean_box_id(read(paper, "box_id")) != span_box:
                # The span claims one box and its paper another: index corruption.
                index.conflicted_span_ids.add(span_id)
                continue
            index.spans[span_id] = span
        return index

    def resolve(self, evidence_id: str) -> Any | None:
        if evidence_id in self.conflicted_span_ids:
            return None
        return self.spans.get(evidence_id)

    def holds_paper(self, paper_id: str) -> bool:
        return paper_id in self.paper_ids

    def locator_of(self, evidence_id: str) -> dict[str, Any] | None:
        """Where the cited span says it is, copying only the fields that span carries.

        No page, section or paragraph is ever inferred here: if the span has no
        `page_start`, the locator says "段落 N" or "位置未知" and nothing else.
        """

        span = self.resolve(evidence_id)
        if span is None:
            return None
        return {
            "evidence_id": evidence_id,
            "paper_id": read(span, "paper_id"),
            "section": read(span, "section"),
            "page_start": read(span, "page_start"),
            "page_end": read(span, "page_end"),
            "paragraph_index": read(span, "paragraph_index"),
            # Same wording `search_box` and task 3.7's reader use, so the views
            # cannot disagree about what "段落 5" means.
            "locator": locator_for(
                read(span, "page_start"), read(span, "page_end"), read(span, "paragraph_index")
            ),
            # The span's own words, so a card field can be cited with the original
            # text rather than with the summarised value shown on the card.
            "text": read(span, "text", ""),
        }


class PaperSpanRecall:
    """`EvidenceSpan` text for one box, with the translation as a second match channel."""

    source_type = SOURCE_PAPER

    def __init__(self, store: PaperSource, context: BoxContext, report: RecallReport) -> None:
        self.store = store
        self.context = context
        self.report = report

    def docs(self) -> list[RecallDoc]:
        try:
            papers = {
                str(read(paper, "id", "")): paper
                for paper in read_records(self.store, self.context, plain="papers", scoped="list_papers")
            }
            spans = read_records(self.store, self.context, plain="spans", scoped="list_spans")
        except BoxScopeError:
            raise
        except Exception as exc:  # a broken index must not read as "nothing matched"
            raise SourceUnavailable(
                self.source_type,
                RETRIEVAL_SOURCE_UNAVAILABLE,
                f"论文片段索引暂不可用（{type(exc).__name__}），本次未能确认全部出处。",
                retryable=True,
            ) from exc

        docs: list[RecallDoc] = []
        for span in spans:
            self.report.count_seen(self.source_type)
            span_id = str(read(span, "id", ""))
            span_box = clean_box_id(read(span, "box_id"))
            if not span_box:
                self.report.drop(self.source_type, span_id, "evidence_span", self.report.UNSCOPED)
                continue
            try:
                self.context.require_box(span_box, object_id=span_id, object_type="evidence_span")
            except BoxScopeError as exc:
                self.report.drop(self.source_type, span_id, "evidence_span", exc.code)
                continue
            paper = papers.get(str(read(span, "paper_id", "")))
            if paper is None:
                self.report.drop(self.source_type, span_id, "evidence_span", self.report.SOURCE_MISSING)
                continue
            if clean_box_id(read(paper, "box_id")) != span_box:
                self.report.drop(self.source_type, span_id, "evidence_span", self.report.BOX_CONFLICT)
                continue
            text = str(read(span, "text", ""))
            if not text.strip():
                self.report.drop(
                    self.source_type,
                    span_id,
                    "evidence_span",
                    self.report.TEXT_MISSING,
                )
                continue
            translated = read(span, "translated_text")
            # A span whose translation is marked failed keeps whatever text the
            # index still holds, but that text must not become matchable evidence.
            translation_status = read(span, "translation_status")
            translated_text = (
                str(translated) if translated and translation_status != "failed" else None
            )
            page_start = read(span, "page_start")
            paragraph_index = read(span, "paragraph_index")
            docs.append(
                RecallDoc(
                    source_type=self.source_type,
                    box_id=self.context.box_id,
                    source_object_id=span_id,
                    searchable=text,
                    quoted_text=text,
                    evidence_ids=[span_id],
                    translated_searchable=translated_text,
                    paragraph_index=paragraph_index,
                    page_start=page_start,
                    position_kind=(
                        POSITION_PAGE
                        if page_start is not None
                        else POSITION_PARAGRAPH
                        if paragraph_index is not None
                        else POSITION_UNKNOWN
                    ),
                    provenance={
                        "paper_id": read(paper, "id"),
                        "paper_title": read(paper, "title"),
                        "section": read(span, "section"),
                        "page_start": page_start,
                        "page_end": read(span, "page_end"),
                        "paragraph_index": paragraph_index,
                        "locator": locator_for(page_start, read(span, "page_end"), paragraph_index),
                        "original_text": text,
                        "language": read(span, "language"),
                        "translated_text": translated_text,
                        "translated_language": read(span, "translated_language"),
                        "translation_status": read(span, "translation_status"),
                        "paper_processing_status": read(paper, "processing_status"),
                    },
                )
            )
        return docs


class ExperimentCardRecall:
    """One candidate per card field, with that field's own evidence ids."""

    source_type = SOURCE_EXPERIMENT

    def __init__(
        self,
        store: CardSource,
        context: BoxContext,
        report: RecallReport,
        evidence: EvidenceIndex,
    ) -> None:
        self.store = store
        self.context = context
        self.report = report
        self.evidence = evidence

    def docs(self) -> list[RecallDoc]:
        try:
            cards = read_records(
                self.store, self.context, plain="list", scoped="list_experiments"
            )
        except BoxScopeError:
            raise
        except Exception as exc:
            raise SourceUnavailable(
                self.source_type,
                RETRIEVAL_SOURCE_UNAVAILABLE,
                f"实验卡片索引暂不可用（{type(exc).__name__}），本次未能确认全部出处。",
                retryable=True,
            ) from exc

        docs: list[RecallDoc] = []
        for card in cards:
            self.report.count_seen(self.source_type)
            card_id = str(read(card, "id", ""))
            card_box = clean_box_id(read(card, "box_id"))
            if not card_box:
                self.report.drop(self.source_type, card_id, "experiment_info", self.report.UNSCOPED)
                continue
            try:
                self.context.require_box(card_box, object_id=card_id, object_type="experiment_info")
            except BoxScopeError as exc:
                self.report.drop(self.source_type, card_id, "experiment_info", exc.code)
                continue
            if not self._card_paper_visible(card, card_id):
                continue
            docs.extend(self._card_docs(card, card_id))
        return docs

    def _card_paper_visible(self, card: Any, card_id: str) -> bool:
        """A card may only describe a paper this box can open.

        Checked only when the paper index was actually read: if the paper source
        is down, the fields below still get dropped for unverifiable evidence, and
        that is reported as a partial run instead of a silent pass.
        """

        if not self.evidence.built:
            return True
        paper_id = read(card, "paper_id")
        if not paper_id:
            return True
        if self.evidence.holds_paper(str(paper_id)):
            return True
        self.report.drop(
            self.source_type,
            card_id,
            "experiment_info",
            self.report.SOURCE_MISSING,
            details={"paper_id": str(paper_id)},
        )
        return False

    def _card_docs(self, card: Any, card_id: str) -> list[RecallDoc]:
        docs: list[RecallDoc] = []
        for field_name, field_label in SCALAR_FIELDS:
            value = read(card, field_name)
            if not str(value or "").strip():
                continue
            docs.append(
                self._field_doc(
                    card,
                    card_id=card_id,
                    field_key=field_name,
                    field_label=field_label,
                    field_name_text=field_name,
                    searchable=str(value),
                    quoted=str(value),
                    evidence_ids=self._mapped_evidence(card, field_name),
                    value_fields={"raw_value": str(value)},
                )
            )
        for bucket_name, bucket_label in VALUE_BUCKETS:
            for position, item in enumerate(read(card, bucket_name, []) or []):
                doc = self._value_doc(card, card_id, bucket_name, bucket_label, position, item)
                if doc is not None:
                    docs.append(doc)
        for position, text in enumerate(read(card, "limitations", []) or []):
            if not str(text or "").strip():
                continue
            field_key = f"limitations[{position}]"
            docs.append(
                self._field_doc(
                    card,
                    card_id=card_id,
                    field_key=field_key,
                    field_label=LIMITATIONS_LABEL,
                    field_name_text="limitations",
                    searchable=str(text),
                    quoted=str(text),
                    evidence_ids=self._mapped_evidence(card, field_key),
                    value_fields={"raw_value": str(text)},
                )
            )
        return [doc for doc in docs if doc is not None]

    def _value_doc(
        self,
        card: Any,
        card_id: str,
        bucket_name: str,
        bucket_label: str,
        position: int,
        item: Any,
    ) -> RecallDoc | None:
        name = str(read(item, "name", "") or "")
        raw_value = read(item, "raw_value")
        normalized = read(item, "normalized_value")
        unit = read(item, "unit")
        if raw_value not in (None, ""):
            quoted = str(raw_value)
        elif normalized not in (None, ""):
            quoted = f"{normalized} {read(item, 'normalized_unit') or unit or ''}".strip()
        else:
            quoted = ""
        searchable = " ".join(part for part in (name, quoted) if part)
        if not searchable:
            return None
        return self._field_doc(
            card,
            card_id=card_id,
            field_key=f"{bucket_name}[{position}]",
            field_label=f"{bucket_label}·{name}" if name else bucket_label,
            field_name_text=name,
            searchable=searchable,
            quoted=quoted or searchable,
            evidence_ids=[str(eid) for eid in read(item, "evidence_ids", []) or [] if eid],
            value_fields={
                "name": name or None,
                "raw_value": str(raw_value) if raw_value not in (None, "") else None,
                "normalized_value": normalized,
                "normalized_unit": read(item, "normalized_unit"),
                "unit": unit,
                "role": read(item, "role"),
                "data_type": read(item, "data_type"),
                "review_status": read(item, "review_status"),
            },
        )

    def _field_doc(
        self,
        card: Any,
        *,
        card_id: str,
        field_key: str,
        field_label: str,
        field_name_text: str,
        searchable: str,
        quoted: str,
        evidence_ids: list[str],
        value_fields: dict[str, Any],
    ) -> RecallDoc | None:
        verified, unverified = self._split_evidence(evidence_ids)
        if unverified:
            # Provenance that cannot be checked is not evidence: the field is
            # excluded and the reason reported, instead of being returned with a
            # dangling citation the UI would render as if it were traceable.
            self.report.drop(
                self.source_type,
                f"{card_id}#{field_key}",
                "experiment_field",
                self.report.EVIDENCE_UNVERIFIABLE,
                details={"evidence_ids": unverified},
            )
            return None
        refs = [
            ref for ref in (self.evidence.locator_of(eid) for eid in verified) if ref is not None
        ]
        provenance: dict[str, Any] = {
            "experiment_info_id": card_id,
            "paper_id": read(card, "paper_id"),
            "experiment_name": read(card, "name"),
            "field_key": field_key,
            "field_label": field_label,
            "locator": field_label,
            "card_review_status": read(card, "review_status"),
            "evidence_status": "resolved" if refs else "no_evidence",
            "has_paper_evidence": bool(refs),
            "evidence_refs": refs,
        }
        for key, value in value_fields.items():
            if value not in (None, ""):
                provenance[key] = value
        return RecallDoc(
            source_type=self.source_type,
            box_id=self.context.box_id,
            source_object_id=card_id,
            searchable=searchable,
            quoted_text=quoted,
            evidence_ids=list(verified),
            # A card field stores canonical English names (`equilibrium_capacity`)
            # while member A asks in Chinese, and the words a user would ask with
            # are the ones in the cited span. So the field is also matched against
            # its own evidence text — never against another box's, because these
            # spans were resolved inside this box above.
            evidence_searchable=" ".join(str(ref.get("text") or "") for ref in refs).strip() or None,
            field_name_text=field_name_text,
            position_kind=POSITION_FIELD,
            provenance=provenance,
        )

    def _split_evidence(self, ids: list[str]) -> tuple[list[str], list[str]]:
        verified: list[str] = []
        unverified: list[str] = []
        for evidence_id in ids:
            if self.evidence.resolve(evidence_id) is None:
                unverified.append(evidence_id)
            else:
                verified.append(evidence_id)
        return verified, unverified

    def _mapped_evidence(self, card: Any, field_key: str) -> list[str]:
        """The contract's per-field map for fields with no nested object.

        `field_evidence` is what task 3.6 writes through
        `ExperimentInfo.set_field_evidence`; the record-level `evidence_ids` union is
        deliberately never read here, or a field would borrow another field's
        provenance.
        """

        mapping = read(card, "field_evidence", {}) or {}
        return [str(eid) for eid in mapping.get(field_key, []) if eid]


class NoteRecall:
    """One candidate per note paragraph, plus one for the title line."""

    source_type = SOURCE_NOTE

    def __init__(self, store: NoteSource, context: BoxContext, report: RecallReport) -> None:
        self.store = store
        self.context = context
        self.report = report

    def docs(self) -> list[RecallDoc]:
        try:
            notes = read_records(
                self.store, self.context, plain="list", scoped="list_notes"
            )
        except BoxScopeError:
            raise
        except Exception as exc:
            raise SourceUnavailable(
                self.source_type,
                RETRIEVAL_SOURCE_UNAVAILABLE,
                f"笔记索引暂不可用（{type(exc).__name__}），本次未能确认全部出处。",
                retryable=True,
            ) from exc

        docs: list[RecallDoc] = []
        for note in notes:
            self.report.count_seen(self.source_type)
            note_id = str(read(note, "id", ""))
            note_box = clean_box_id(read(note, "box_id"))
            if not note_box:
                self.report.drop(self.source_type, note_id, "note", self.report.UNSCOPED)
                continue
            try:
                self.context.require_box(note_box, object_id=note_id, object_type="note")
            except BoxScopeError as exc:
                self.report.drop(self.source_type, note_id, "note", exc.code)
                continue
            title = str(read(note, "title") or "").strip()
            if title:
                docs.append(self._doc(note, note_id, title, None, POSITION_NOTE_TITLE))
            paragraphs = note_paragraphs(str(read(note, "content", "")))
            for position, paragraph in enumerate(paragraphs):
                docs.append(self._doc(note, note_id, paragraph, position, POSITION_NOTE_PARAGRAPH))
        return docs

    def _doc(self, note: Any, note_id: str, text: str, position: int | None, kind: str) -> RecallDoc:
        return RecallDoc(
            source_type=self.source_type,
            box_id=self.context.box_id,
            source_object_id=note_id,
            searchable=text,
            quoted_text=text,
            paragraph_index=position,
            position_kind=kind,
            provenance={
                "note_id": note_id,
                "note_title": read(note, "title"),
                "note_source": read(note, "source", "manual"),
                "paragraph_index": position,
                "position_kind": kind,
                # A note has no page: the position is the paragraph block the text
                # came from, and the index is the same 0-based one the span
                # locators use, so "段落 2" means one thing across the box.
                "locator": (
                    locator_for(None, None, position, kind="笔记")
                    if position is not None
                    else NOTE_TITLE_LOCATOR
                ),
                "note_updated_at": read(note, "updated_at"),
                # Notes are the user's own words: they are a source, never a paper
                # citation, so no evidence id is attached to them.
                "evidence_status": "note_text",
            },
        )


@dataclass
class RecallBatch:
    docs: list[RecallDoc]
    report: RecallReport
    evidence: EvidenceIndex
    searched: list[str]
    unavailable: list[SourceUnavailable]

    @property
    def complete(self) -> bool:
        return not self.unavailable

    def to_summary(self) -> dict[str, Any]:
        summary = self.report.summary()
        summary["sources_searched"] = list(self.searched)
        summary["sources_unavailable"] = [failure.to_dict() for failure in self.unavailable]
        return summary


class RecallCatalog:
    """Reads the box's three source types, scoped before any ranking happens."""

    def __init__(
        self,
        context: BoxContext,
        *,
        papers: PaperSource | None = None,
        cards: CardSource | None = None,
        notes: NoteSource | None = None,
        sources: Sequence[str] = (SOURCE_PAPER, SOURCE_EXPERIMENT, SOURCE_NOTE),
    ) -> None:
        self.context = context
        self.papers = papers
        self.cards = cards
        self.notes = notes
        self.sources = tuple(sources)

    def recall(self) -> RecallBatch:
        report = RecallReport()
        searched: list[str] = []
        unavailable: list[SourceUnavailable] = []
        docs: list[RecallDoc] = []

        # The span index is also the provenance authority for card evidence, so it
        # is built whenever a paper store was handed in — even when the caller
        # asked only for card or note results and no span should be returned.
        paper_index = EvidenceIndex.build(self.context, self.papers)

        # An unreadable span index is a coverage gap, not an empty box: card fields
        # would then be unverifiable and spans unquotable, so the run says which
        # source failed instead of answering as though the box were empty.
        index_failed = paper_index.build_error is not None
        if index_failed:
            unavailable.append(
                SourceUnavailable(
                    SOURCE_PAPER,
                    RETRIEVAL_SOURCE_UNAVAILABLE,
                    f"论文片段索引暂不可用（{paper_index.build_error}），本次未能确认全部出处。",
                    retryable=True,
                )
            )

        recalls: list[tuple[str, Any]] = []
        if SOURCE_PAPER in self.sources and not index_failed:
            recalls.append((SOURCE_PAPER, PaperSpanRecall(self.papers, self.context, report)))
        if SOURCE_EXPERIMENT in self.sources:
            recalls.append(
                (SOURCE_EXPERIMENT, ExperimentCardRecall(self.cards, self.context, report, paper_index))
            )
        if SOURCE_NOTE in self.sources:
            recalls.append((SOURCE_NOTE, NoteRecall(self.notes, self.context, report)))

        for name, recall in recalls:
            store = {SOURCE_PAPER: self.papers, SOURCE_EXPERIMENT: self.cards, SOURCE_NOTE: self.notes}[name]
            if store is None:
                unavailable.append(
                    SourceUnavailable(
                        name,
                        RETRIEVAL_SOURCE_UNAVAILABLE,
                        f"{SOURCE_LABELS[name]}不可用：来源未接入本次检索。",
                    )
                )
                continue
            # `searched` means "this source was actually read": a store that raised
            # belongs in `unavailable` only, or a fully broken run would look like
            # a partial one and the caller would retry instead of re-indexing.
            try:
                docs.extend(recall.docs())
            except SourceUnavailable as failure:
                unavailable.append(failure)
            else:
                searched.append(name)

        return RecallBatch(
            docs=docs,
            report=report,
            evidence=paper_index,
            searched=searched,
            unavailable=unavailable,
        )


__all__ = [
    "DroppedRecord",
    "EvidenceIndex",
    "ExperimentCardRecall",
    "NoteRecall",
    "PaperSpanRecall",
    "RecallBatch",
    "RecallCatalog",
    "RecallDoc",
    "RecallReport",
    "SourceUnavailable",
    "clean_box_id",
    "quote_snippet",
    "read",
]
