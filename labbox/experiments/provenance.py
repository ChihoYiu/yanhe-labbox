"""From one card field to the paper text that supports it.

This is the whole point of task 3.7: a field on an experiment card carries its own
`evidence_ids` (or, for fields with no nested object, an entry in
`ExperimentInfo.field_evidence`) and those ids have to come back as a locatable
piece of the original paper — paper title, page, paragraph, verbatim text.

The records themselves are task 3.6's (`labbox.extraction.models`): this module is a
read-only projection of them and never defines a second experiment model.

Three rules the types here encode:

1. Resolution is box-scoped. An id that belongs to another box yields no span and
   no text, only a reason, so a card can never render evidence from outside its
   box.
2. A field with no resolvable evidence is reported as such. The UI gets
   :attr:`FieldEvidence.is_citable` = False and must not draw a link: a click that
   goes nowhere is a fabricated citation.
3. Position degrades in steps. `page_start` wins; without it, section and
   :attr:`Locator.label` say "段落 N" and :attr:`Locator.has_page` stays False so no
   screen can claim it jumped to a page.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from labbox.extraction.models import VALUE_CATEGORIES, ExperimentInfo
from labbox.parsing.models import EvidenceSpan
from labbox.parsing.store import PaperStore

# Why a field has no usable evidence.
STATUS_RESOLVED = "resolved"
STATUS_NO_EVIDENCE = "no_evidence"
STATUS_UNRESOLVED = "unresolved"

# Why one id inside a field's `evidence_ids` produced nothing.
REASON_MISSING = "missing"
REASON_OTHER_BOX = "other_box"
REASON_BOX_MISMATCH = "box_mismatch"

REASON_MESSAGES: dict[str, str] = {
    REASON_MISSING: "引用的证据片段已不在当前盒子中",
    REASON_OTHER_BOX: "引用的证据片段属于其他课题盒子，已按盒子隔离规则忽略",
    REASON_BOX_MISMATCH: "证据片段所属盒子与卡片不一致，已忽略",
}

RECORD_KEY = "__record__"


def evidence_anchor(evidence_id: str) -> str:
    """DOM id of the span inside the reading view."""

    return f"evidence-{evidence_id}"


def evidence_panel_anchor(evidence_id: str) -> str:
    """DOM id of the same span's entry in the evidence panel."""

    return f"panel-{evidence_id}"


def reader_page_url(paper_id: str) -> str:
    """The reading view of one paper, opened at the top."""

    return f"reader-{paper_id}.html"


def reader_url(paper_id: str, evidence_id: str) -> str:
    """Where a "查看依据" click goes: that paper's reading view, at that span.

    One file per paper keeps the page list stable when a box holds several papers;
    the fragment is what the browser scrolls to and what `:target` highlights.
    """

    return f"{reader_page_url(paper_id)}#{evidence_anchor(evidence_id)}"


def reader_panel_url(paper_id: str, evidence_id: str) -> str:
    """Same jump, but landing on the evidence panel instead of the body text."""

    return f"{reader_page_url(paper_id)}#{evidence_panel_anchor(evidence_id)}"


@dataclass(frozen=True)
class Locator:
    """Human-readable position of a span, with the page/paragraph distinction kept."""

    page_start: int | None = None
    page_end: int | None = None
    paragraph_index: int | None = None
    section: str | None = None

    @classmethod
    def of(cls, span: EvidenceSpan) -> "Locator":
        return cls(
            page_start=span.page_start,
            page_end=span.page_end,
            paragraph_index=span.paragraph_index,
            section=span.section,
        )

    @property
    def has_page(self) -> bool:
        return self.page_start is not None

    @property
    def page_label(self) -> str | None:
        if self.page_start is None:
            return None
        if self.page_end not in (None, self.page_start):
            return f"第 {self.page_start}-{self.page_end} 页"
        return f"第 {self.page_start} 页"

    @property
    def position_kind(self) -> str:
        """`page` / `paragraph` / `section` / `unknown` — what the UI may claim."""

        if self.page_start is not None:
            return "page"
        if self.paragraph_index is not None:
            return "paragraph"
        if self.section:
            return "section"
        return "unknown"

    @property
    def label(self) -> str:
        """Never mentions a page unless there is one.

        `paragraph_index` is printed as-is (0-based, contract section 5) because it
        is the same number the parsed index and `search_box` report; a second
        numbering would make the two views disagree about "段落 5".
        """

        if self.page_start is not None:
            main = self.page_label or ""
        elif self.paragraph_index is not None:
            main = f"段落 {self.paragraph_index}"
        elif self.section:
            main = "无页码与段落序号，按章节定位"
        else:
            main = "位置未知"
        if self.section and self.position_kind != "section":
            return f"{self.section} · {main}"
        return main

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_start": self.page_start,
            "page_end": self.page_end,
            "paragraph_index": self.paragraph_index,
            "section": self.section,
            "has_page": self.has_page,
            "kind": self.position_kind,
            "label": self.label,
        }


@dataclass(frozen=True)
class EvidenceRef:
    """A resolved span, ready to render as a citation."""

    evidence_id: str
    paper_id: str
    box_id: str
    text: str
    paper_title: str | None
    locator: Locator
    translated_text: str | None = None
    language: str | None = None

    @classmethod
    def of(cls, span: EvidenceSpan, paper_title: str | None) -> "EvidenceRef":
        return cls(
            evidence_id=span.id,
            paper_id=span.paper_id,
            box_id=span.box_id,
            text=span.text,
            paper_title=paper_title,
            locator=Locator.of(span),
            translated_text=span.translated_text,
            language=span.language,
        )

    @property
    def title_label(self) -> str:
        return self.paper_title or "（标题未知论文）"

    @property
    def anchor(self) -> str:
        return evidence_anchor(self.evidence_id)

    @property
    def url(self) -> str:
        return reader_url(self.paper_id, self.evidence_id)

    @property
    def panel_url(self) -> str:
        return reader_panel_url(self.paper_id, self.evidence_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "paper_id": self.paper_id,
            "box_id": self.box_id,
            "paper_title": self.paper_title,
            "text": self.text,
            "translated_text": self.translated_text,
            "language": self.language,
            "url": self.url,
            "panel_url": self.panel_url,
            "locator": self.locator.to_dict(),
        }


@dataclass(frozen=True)
class FieldNote:
    """Which card field an evidence span was read for.

    Carried into the reading view so the jump keeps its meaning: landing on a
    paragraph without saying "this is the source for 条件·温度" leaves the user to
    guess what the highlight is supposed to prove.
    """

    field_key: str
    field_label: str
    experiment_id: str
    experiment_name: str | None
    paper_title: str | None

    @property
    def summary(self) -> str:
        card = self.experiment_name or self.paper_title or "未命名实验"
        return f"{card} · {self.field_label}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "field_key": self.field_key,
            "field_label": self.field_label,
            "experiment_id": self.experiment_id,
            "experiment_name": self.experiment_name,
            "paper_title": self.paper_title,
            "summary": self.summary,
        }


@dataclass
class FieldEvidence:
    """Everything the UI needs to render one field's "查看依据" state."""

    field_key: str
    status: str
    refs: list[EvidenceRef]
    unavailable: list[dict[str, str]]

    @property
    def is_citable(self) -> bool:
        return self.status == STATUS_RESOLVED and bool(self.refs)

    @property
    def state_label(self) -> str:
        if self.is_citable:
            return f"{len(self.refs)} 条依据"
        if self.status == STATUS_NO_EVIDENCE:
            return "暂无出处"
        return "出处不可用"

    @property
    def note(self) -> str | None:
        """Why an intended citation is gone, for the tooltip next to 出处不可用."""

        if not self.unavailable:
            return None
        reasons = {item["reason"] for item in self.unavailable}
        return "；".join(REASON_MESSAGES.get(reason, reason) for reason in sorted(reasons))

    def to_dict(self) -> dict[str, Any]:
        return {
            "field_key": self.field_key,
            "status": self.status,
            "state": self.state_label,
            "is_citable": self.is_citable,
            "note": self.note,
            "refs": [ref.to_dict() for ref in self.refs],
            "unavailable": list(self.unavailable),
        }


def ids_of_field(experiment: ExperimentInfo, field_key: str) -> list[str]:
    """The evidence ids one concrete field claims — never the record-level list.

    `field_key` addresses a nested item (`conditions[0]`) or a `field_evidence` entry
    (`name`, `research_object`, `limitations[1]`). This is the read side of the
    addressing task 3.6 writes through `ExperimentInfo.set_field_evidence`; keeping it
    here means the card resolves ids without touching the extractor's internals.
    """

    category, _, index = field_key.partition("[")
    if category in VALUE_CATEGORIES:
        bucket = getattr(experiment, category)
        position = int(index.rstrip("]")) if index else None
        if position is None or not 0 <= position < len(bucket):
            return []
        return list(bucket[position].evidence_ids)
    return list(experiment.field_evidence.get(field_key, []))


def resolve_field(
    papers: PaperStore,
    experiment: ExperimentInfo,
    field_key: str,
) -> FieldEvidence:
    """Turn one field's evidence ids into located paper text.

    The record-level `ExperimentInfo.evidence_ids` is only reachable through
    :data:`RECORD_KEY`, so per-field rendering structurally cannot borrow the whole
    record's list.
    """

    if field_key == RECORD_KEY:
        ids = list(experiment.evidence_ids)
    else:
        ids = ids_of_field(experiment, field_key)

    refs: list[EvidenceRef] = []
    unavailable: list[dict[str, str]] = []
    seen: set[str] = set()
    for evidence_id in ids:
        if evidence_id in seen:
            continue
        seen.add(evidence_id)
        span = papers.span_in_box(evidence_id, experiment.box_id)
        if span is None:
            owner = papers.span_owner_box(evidence_id)
            reason = REASON_MISSING if owner is None else (
                REASON_OTHER_BOX if owner != experiment.box_id else REASON_MISSING
            )
            unavailable.append({"evidence_id": evidence_id, "reason": reason})
            continue
        if span.box_id != experiment.box_id:
            # The paper is in this box but the span row claims another one:
            # hand-edited index, so refuse to render it.
            unavailable.append(
                {"evidence_id": evidence_id, "reason": REASON_BOX_MISMATCH}
            )
            continue
        paper = papers.paper_in_box(span.paper_id, experiment.box_id)
        refs.append(EvidenceRef.of(span, paper.title if paper else None))

    if refs:
        status = STATUS_RESOLVED
    elif unavailable:
        status = STATUS_UNRESOLVED
    else:
        status = STATUS_NO_EVIDENCE
    return FieldEvidence(
        field_key=field_key, status=status, refs=refs, unavailable=unavailable
    )


def collect_notes(
    entries: Iterable[tuple[ExperimentInfo, FieldEvidence, str]],
) -> dict[str, list[FieldNote]]:
    """Invert resolved evidence into `evidence_id -> card fields that cite it`.

    Feeds the reading view: each highlighted paragraph says which card fields it is
    the source for, which is what makes the jump verifiable instead of decorative.
    One span usually serves several fields, hence the list.
    """

    notes: dict[str, list[FieldNote]] = {}
    for experiment, evidence, label in entries:
        if not evidence.is_citable:
            continue
        for ref in evidence.refs:
            note = FieldNote(
                field_key=evidence.field_key,
                field_label=label,
                experiment_id=experiment.id,
                experiment_name=experiment.name,
                paper_title=ref.paper_title,
            )
            bucket = notes.setdefault(ref.evidence_id, [])
            if note not in bucket:
                bucket.append(note)
    return notes
