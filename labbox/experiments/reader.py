"""Reading view: the paper's own text, page by page, with an anchor per evidence span.

The view is built from the stored `EvidenceSpan[]` rather than by re-opening the
PDF: those spans *are* the citable units (task 3.2 indexes body paragraphs and
records their page), so a highlight here and a citation in the card address exactly
the same object. Rendering the PDF itself needs a viewer this repo does not have yet,
which is the case the brief covers with "at least open an evidence panel holding the
verbatim fragment and its position metadata" — that fallback is what
:meth:`ReaderDocument.panels` guarantees, page jump or not.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from labbox.parsing.store import PaperStore

from .provenance import (
    FieldNote,
    Locator,
    evidence_anchor,
    evidence_panel_anchor,
)


@dataclass
class ReaderBlock:
    """One indexed paragraph, addressable as `#evidence-<id>`."""

    evidence_id: str
    text: str
    translated_text: str | None
    section: str | None
    page_start: int | None
    page_end: int | None
    paragraph_index: int | None
    notes: list[FieldNote] = field(default_factory=list)

    @property
    def anchor(self) -> str:
        return evidence_anchor(self.evidence_id)

    @property
    def panel_anchor(self) -> str:
        return evidence_panel_anchor(self.evidence_id)

    @property
    def is_cited(self) -> bool:
        return bool(self.notes)

    @property
    def position_label(self) -> str:
        """Same wording rules as the card: no page is ever claimed without one."""

        if self.page_start is not None:
            if self.page_end not in (None, self.page_start):
                return f"第 {self.page_start}-{self.page_end} 页"
            return f"第 {self.page_start} 页"
        if self.paragraph_index is not None:
            return f"段落 {self.paragraph_index}"
        return "位置未知"

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "anchor": self.anchor,
            "text": self.text,
            "translated_text": self.translated_text,
            "section": self.section,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "paragraph_index": self.paragraph_index,
            "position": self.position_label,
            "is_cited": self.is_cited,
            "supports": [note.to_dict() for note in self.notes],
        }


@dataclass
class ReaderPage:
    page_number: int | None
    blocks: list[ReaderBlock] = field(default_factory=list)

    @property
    def title(self) -> str:
        if self.page_number is not None:
            return f"第 {self.page_number} 页"
        return "按段落顺序（无页码）"

    def to_dict(self) -> dict[str, Any]:
        return {"page_number": self.page_number, "title": self.title,
                "blocks": [block.to_dict() for block in self.blocks]}


@dataclass
class ReaderDocument:
    paper_id: str
    box_id: str
    paper_title: str
    pages: list[ReaderPage]
    panels: list[dict[str, Any]]
    processing_status: str
    warnings: list[str]

    @property
    def has_page_numbers(self) -> bool:
        return any(page.page_number is not None for page in self.pages)

    @property
    def blocks(self) -> list[ReaderBlock]:
        return [block for page in self.pages for block in page.blocks]

    def cited_blocks(self) -> list[ReaderBlock]:
        return [block for block in self.blocks if block.is_cited]

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper_id": self.paper_id,
            "box_id": self.box_id,
            "paper_title": self.paper_title,
            "processing_status": self.processing_status,
            "warnings": list(self.warnings),
            "has_page_numbers": self.has_page_numbers,
            "pages": [page.to_dict() for page in self.pages],
            "panels": list(self.panels),
        }


def build_reader(
    papers: PaperStore,
    *,
    box_id: str,
    paper_id: str,
    notes: dict[str, list[FieldNote]] | None = None,
) -> ReaderDocument:
    """Assemble one paper's reading view, annotated with the card fields it backs.

    `notes` maps `evidence_id -> fields`; it comes from the cards in this box, which
    is what lets the reader say "这段支撑卡片里的 条件·温度" instead of highlighting
    an anonymous paragraph.
    """

    paper = papers.paper_in_box(paper_id, box_id)
    if paper is None:
        raise LookupError(f"盒子 {box_id} 中没有论文 {paper_id}")

    notes = notes or {}
    blocks: list[ReaderBlock] = []
    for span in papers.spans(box_id, paper_id=paper_id):
        blocks.append(
            ReaderBlock(
                evidence_id=span.id,
                text=span.text,
                translated_text=span.translated_text,
                section=span.section,
                page_start=span.page_start,
                page_end=span.page_end,
                paragraph_index=span.paragraph_index,
                notes=list(notes.get(span.id, [])),
            )
        )

    blocks.sort(key=lambda block: (block.page_start if block.page_start is not None else 10**9,
                                   block.paragraph_index if block.paragraph_index is not None else 10**9))

    pages: list[ReaderPage] = []
    index: dict[int | None, ReaderPage] = {}
    for block in blocks:
        page = index.get(block.page_start)
        if page is None:
            page = ReaderPage(page_number=block.page_start)
            index[block.page_start] = page
            pages.append(page)
        page.blocks.append(block)

    return ReaderDocument(
        paper_id=paper.id,
        box_id=box_id,
        paper_title=paper.title or "（标题未知论文）",
        pages=pages,
        panels=[
            panel
            for panel in (
                evidence_panel(block, paper.title, paper_id=paper.id, box_id=box_id)
                for block in blocks
            )
            if panel is not None
        ],
        processing_status=paper.processing_status,
        warnings=list(paper.warnings),
    )


def evidence_panel(
    block: ReaderBlock,
    paper_title: str | None,
    *,
    paper_id: str | None = None,
    box_id: str | None = None,
) -> dict[str, Any] | None:
    """Panel entry for a cited block: verbatim text plus position metadata.

    Uncited paragraphs get no entry — a panel full of text nobody referenced would
    bury the one fragment the user actually clicked.
    """

    if not block.notes:
        return None
    locator = Locator(
        page_start=block.page_start,
        page_end=block.page_end,
        paragraph_index=block.paragraph_index,
        section=block.section,
    )
    return {
        "evidence_id": block.evidence_id,
        "paper_id": paper_id,
        "box_id": box_id,
        "anchor": block.panel_anchor,
        "block_anchor": block.anchor,
        "locator": locator.to_dict(),
        "position": locator.label,
        "paper_title": paper_title or "（标题未知论文）",
        "text": block.text,
        "translated_text": block.translated_text,
        "supports": [note.to_dict() for note in block.notes],
    }


def merge_notes(
    sources: Iterable[dict[str, list[FieldNote]]],
) -> dict[str, list[FieldNote]]:
    """Combine per-card note maps, since one box usually holds several cards."""

    merged: dict[str, list[FieldNote]] = {}
    for source in sources:
        for evidence_id, notes in source.items():
            bucket = merged.setdefault(evidence_id, [])
            bucket.extend(note for note in notes if note not in bucket)
    return merged
