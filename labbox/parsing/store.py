"""Minimal in-memory, box-scoped store for parsed papers.

Deliberately not a database: task 3.2 owns parsing. The store exists so the
parser output can be searched and handed to the UI, and so a parse run can be
saved to / reloaded from one JSON document.

Task 4.1 hardened it without changing that contract: papers live in one bucket
per `box_id`, so `papers()` / `spans()` read a single partition instead of
scanning every box and filtering. A record whose `box_id` is missing or
disagrees with its parent paper is quarantined on the way in — it never becomes a
retrieval candidate, and it is never re-labelled into a guessed box.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import EvidenceSpan, PageText, Paper, ParseResult, ProcessingStatus, utc_now


class StoreError(ValueError):
    pass


REASON_MISSING_BOX = "INDEX_RECORD_UNSCOPED"
REASON_BOX_MISMATCH = "INDEX_BOX_MISMATCH"
REASON_SOURCE_MISSING = "INDEX_SOURCE_MISSING"


def _quarantine(object_type: str, object_id: str, reason_code: str, *, box_id: Any = None, expected_box_id: Any = None) -> dict[str, Any]:
    """One refused record, in the shape `labbox.boxscope.index` reports."""

    return {
        "object_type": object_type,
        "object_id": object_id,
        "reason_code": reason_code,
        "box_id": box_id or None,
        "expected_box_id": expected_box_id or None,
        "needs_reindex": True,
    }


@dataclass
class StoredPaper:
    paper: Paper
    spans: list[EvidenceSpan]

    # Text-layer lines, kept so metadata can be re-extracted without the PDF. An
    # index saved before task 3.3 has none, and re-extraction says which fields
    # that can cost.
    pages: list[PageText] = field(default_factory=list)


class PaperStore:
    """Papers and evidence spans, always filtered by `box_id`."""

    def __init__(self) -> None:
        self._items: dict[str, StoredPaper] = {}
        # box_id -> paper ids. Every read path goes through it, so an unscoped
        # query has no bucket to read and cannot turn into a whole-library scan.
        self._buckets: dict[str, list[str]] = {}
        self._quarantined: list[dict[str, Any]] = []

    def add(self, result: ParseResult) -> str:
        if result.status in (ProcessingStatus.FAILED, ProcessingStatus.QUEUED, ProcessingStatus.PROCESSING):
            raise StoreError(
                "只有 completed／partial 的解析结果可以入库；"
                f"当前状态为 {result.status.value}"
            )
        if result.paper is None:
            raise StoreError("解析结果缺少 paper 对象")
        box_id = (result.paper.box_id or "").strip()
        if not box_id:
            raise StoreError("论文缺少 box_id：每篇论文必须属于一个课题盒子")
        spans = self._check_spans(box_id, result.paper.id, list(result.spans))
        # A paper only changes box by being re-parsed: drop it from every other
        # bucket first, so it cannot be listed under the box it left.
        for known_box in list(self._buckets):
            if known_box != box_id:
                self._forget_from_bucket(known_box, result.paper.id)
        self._items[result.paper.id] = StoredPaper(
            paper=result.paper, spans=spans, pages=list(result.pages)
        )
        self._buckets.setdefault(box_id, [])
        if result.paper.id not in self._buckets[box_id]:
            self._buckets[box_id].append(result.paper.id)
        return result.paper.id

    def _forget_from_bucket(self, box_id: Any, paper_id: str) -> None:
        bucket = self._buckets.get((box_id or "").strip())
        if bucket and paper_id in bucket:
            bucket.remove(paper_id)

    def _check_spans(self, box_id: str, paper_id: str, spans: list[EvidenceSpan]) -> list[EvidenceSpan]:
        """Keep the spans this box owns; quarantine the rest instead of storing them."""

        kept: list[EvidenceSpan] = []
        for span in spans:
            span_box = (span.box_id or "").strip()
            if span.paper_id != paper_id:
                # The span claims a different source paper: it belongs to that one,
                # and storing it here would hand this paper's box someone else's text.
                self._quarantined.append(
                    _quarantine(
                        "evidence_span",
                        span.id,
                        REASON_SOURCE_MISSING,
                        box_id=span_box,
                        expected_box_id=box_id,
                    )
                )
                continue
            if not span_box:
                self._quarantined.append(
                    _quarantine("evidence_span", span.id, REASON_MISSING_BOX, expected_box_id=box_id)
                )
                continue
            if span_box != box_id:
                self._quarantined.append(
                    _quarantine(
                        "evidence_span",
                        span.id,
                        REASON_BOX_MISMATCH,
                        box_id=span_box,
                        expected_box_id=box_id,
                    )
                )
                continue
            kept.append(span)
        return kept

    @property
    def quarantined(self) -> list[dict[str, Any]]:
        """Records refused at insert or load time, each with its reason code."""

        return list(self._quarantined)

    @property
    def needs_reindex(self) -> bool:
        return bool(self._quarantined)

    def box_ids(self) -> list[str]:
        return sorted(self._buckets)

    def get(self, paper_id: str) -> StoredPaper | None:
        return self._items.get(paper_id)

    def require(self, paper_id: str) -> StoredPaper:
        item = self._items.get(paper_id)
        if item is None:
            raise StoreError(f"论文不存在：{paper_id}")
        return item

    def papers(self, box_id: str) -> list[Paper]:
        cleaned = (box_id or "").strip() if isinstance(box_id, str) else ""
        if not cleaned:
            # No scope, no answer: an empty box id must not widen into "all boxes".
            return []
        return [
            self._items[paper_id].paper
            for paper_id in self._buckets.get(cleaned, [])
            if paper_id in self._items
        ]

    def spans(
        self, box_id: str, *, paper_id: str | None = None
    ) -> list[EvidenceSpan]:
        cleaned = (box_id or "").strip() if isinstance(box_id, str) else ""
        if not cleaned:
            return []
        out: list[EvidenceSpan] = []
        for known_id in self._buckets.get(cleaned, []):
            item = self._items.get(known_id)
            if item is None or (paper_id is not None and known_id != paper_id):
                continue
            out.extend(item.spans)
        return out

    def append_spans(self, paper_id: str, spans: list[EvidenceSpan]) -> int:
        """Add evidence found later (metadata front matter), skipping known ids."""

        item = self.require(paper_id)
        kept = self._check_spans(item.paper.box_id, paper_id, list(spans))
        known = {span.id for span in item.spans}
        added = 0
        for span in kept:
            if span.id in known:
                continue
            item.spans.append(span)
            known.add(span.id)
            added += 1
        item.paper.updated_at = utc_now()
        return added

    def paper_of(self, paper_id: str) -> Paper | None:
        """Unscoped id lookup for background work.

        A request path has to use `paper_in_box`, which is the one that refuses
        another box's paper.
        """

        item = self._items.get(paper_id)
        return item.paper if item else None

    def paper_in_box(self, paper_id: str, box_id: str) -> Paper | None:
        """`paper_of` with the isolation rule applied: another box's paper is
        simply not visible, so callers cannot leak a title by looking it up."""

        cleaned = (box_id or "").strip() if isinstance(box_id, str) else ""
        if not cleaned or paper_id not in self._buckets.get(cleaned, []):
            return None
        item = self._items.get(paper_id)
        return item.paper if item else None

    def span_in_box(self, span_id: str, box_id: str) -> EvidenceSpan | None:
        """Evidence lookup for citation links, scoped to one box."""

        for paper_id in self._buckets.get((box_id or "").strip(), []):
            item = self._items.get(paper_id)
            if item is None:
                continue
            for span in item.spans:
                if span.id == span_id:
                    return span
        return None

    def span_owner_box(self, span_id: str) -> str | None:
        """Which box holds a span id, or `None` when no box holds it.

        Diagnostics only — it deliberately returns a `box_id` and not the span, so
        a stale id copied between boxes can be explained without disclosing the
        other box's text.
        """

        for box_id, paper_ids in self._buckets.items():
            for paper_id in paper_ids:
                item = self._items.get(paper_id)
                if item is not None and any(span.id == span_id for span in item.spans):
                    return box_id
        return None

    def __len__(self) -> int:
        return len(self._items)

    def export(self) -> dict[str, Any]:
        pages = [
            dict(page.to_dict(), paper_id=item.paper.id)
            for item in self._items.values()
            for page in item.pages
        ]
        out: dict[str, Any] = {
            "schema_version": "1.0",
            "papers": [item.paper.to_dict() for item in self._items.values()],
            "spans": [
                span.to_dict() for item in self._items.values() for span in item.spans
            ],
        }
        # Only papers from task 3.3 on carry page lines; an older store stays as compact as it was.
        if pages:
            out["pages"] = pages
        return out

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "PaperStore":
        if "papers" not in payload:
            raise StoreError("索引缺少 papers 字段，请用 parse --json 重新生成")
        store = cls()
        for raw_paper in payload.get("papers", []):
            paper = _paper_from_dict(raw_paper)
            box_id = (paper.box_id or "").strip()
            if not box_id:
                # An index written before box scoping existed. Guessing a home box
                # would attribute the paper to a project it was never in, so the
                # record is refused and reported until it is re-parsed.
                store._quarantined.append(
                    _quarantine("paper", str(raw_paper.get("id", "")), REASON_MISSING_BOX)
                )
                continue
            paper.box_id = box_id
            store._items[paper.id] = StoredPaper(paper=paper, spans=[])
            store._buckets.setdefault(box_id, []).append(paper.id)
        for raw_span in payload.get("spans", []):
            item = store._items.get(raw_span.get("paper_id"))
            if item is None:
                # The parent paper was refused above (or never existed): the span has
                # no box it can be verified against either.
                store._quarantined.append(
                    _quarantine(
                        "evidence_span",
                        str(raw_span.get("id", "")),
                        REASON_SOURCE_MISSING,
                        box_id=raw_span.get("box_id"),
                        expected_box_id=raw_span.get("paper_id"),
                    )
                )
                continue
            kept = store._check_spans(item.paper.box_id, item.paper.id, [_span_from_dict(raw_span)])
            item.spans.extend(kept)
        for raw_page in payload.get("pages", []):
            item = store._items.get(raw_page.get("paper_id"))
            if item is not None:
                item.pages.append(PageText.from_dict(raw_page))
        return store


def _paper_from_dict(raw: dict[str, Any]) -> Paper:
    return Paper(**{key: value for key, value in raw.items() if key in Paper.__dataclass_fields__})


def _span_from_dict(raw: dict[str, Any]) -> EvidenceSpan:
    return EvidenceSpan(
        **{key: value for key, value in raw.items() if key in EvidenceSpan.__dataclass_fields__}
    )
