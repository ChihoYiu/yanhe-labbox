"""Metadata extraction for task 3.3: turn parsed paper text into `Paper` fields.

Reuse over re-reading: the extractor consumes what task 3.2 produced (paper
fields, evidence spans and the raw page lines) and never opens a PDF, so a paper
can be re-extracted from a saved index alone.
"""

from __future__ import annotations

from typing import Callable

from labbox.parsing.models import (
    ErrorInfo,
    EvidenceSpan,
    Paper,
    ParseResult,
    ProcessingStatus,
    ReviewStatus,
    new_id,
    utc_now,
)
from labbox.parsing.segment import normalize_space
from labbox.parsing.store import PaperStore, StoreError

from . import rules
from .errors import (
    META_INPUT_UNREADABLE,
    META_NO_METADATA,
    META_PAPER_NOT_FOUND,
    MetadataError,
)
from .models import (
    FIELD_LABELS,
    FIELD_TARGETS,
    METADATA_FIELDS,
    FieldFinding,
    MetadataResult,
    PaperDocument,
)

_RULES: dict[str, Callable[..., FieldFinding]] = {
    "title": rules.extract_title,
    "authors": rules.extract_authors,
    "year": rules.extract_year,
    "abstract": rules.extract_abstract,
    "keywords": rules.extract_keywords,
    "doi": rules.extract_doi,
    "source_url": rules.extract_source_url,
}


def _norm_text(text: str) -> str:
    return normalize_space(text or "").casefold()


class EvidenceRegistry:
    """Maps a metadata value back to the `EvidenceSpan` that carries it."""

    def __init__(self, document: PaperDocument) -> None:
        self.document = document
        self.spans = list(document.spans)
        self._by_norm = {_norm_text(span.text): span.id for span in self.spans}

    @property
    def original_ids(self) -> set[str]:
        return {span.id for span in self.document.spans}

    def locate(self, needles: list[str]) -> list[str]:
        """Existing spans whose text contains one of `needles` (most specific first)."""

        for needle in needles:
            norm = _norm_text(needle)
            if not norm:
                continue
            ids = [
                span.id
                for span in self.spans
                if norm == _norm_text(span.text) or norm in _norm_text(span.text)
            ]
            if ids:
                return ids[:2]
        return []

    def span_for_line(self, page: int | None, text: str, language: str | None) -> str:
        """Index a front-matter line the body spans dropped (running header, date line)."""

        norm = _norm_text(text)
        existing = self._by_norm.get(norm)
        if existing:
            return existing
        span = EvidenceSpan(
            id=new_id(),
            box_id=self.document.paper.box_id,
            paper_id=self.document.paper.id,
            text=text,
            section=None,
            page_start=page,
            page_end=page,
            paragraph_index=None,
            language=language,
            created_at=utc_now(),
        )
        self.spans.append(span)
        self._by_norm[norm] = span.id
        return span.id


def _needles(finding: FieldFinding) -> list[str]:
    """Search keys for the value's own place in the paper, source lines first."""

    out = [text for _page, text in finding.source_lines if text]
    value = finding.value
    if isinstance(value, str) and value:
        out.append(value)
        if len(value) > 120:
            out.append(value[:120])
    return out


def _attach_evidence(finding: FieldFinding, registry: EvidenceRegistry, paper: Paper) -> None:
    """Every reported value must say where it came from, or say that it cannot."""

    if finding.missing:
        finding.evidence_ids = []
        return

    ids = registry.locate(_needles(finding))
    if ids:
        finding.evidence_ids = ids
        return
    if finding.source_lines:
        finding.evidence_ids = [
            registry.span_for_line(page, text, paper.language)
            for page, text in finding.source_lines
        ]
        return
    if finding.origin == "import":
        # 出处是导入时的那次输入，正文里没有可指向的片段。
        finding.evidence_ids = []
        return

    finding.evidence_ids = []
    finding.review_status = ReviewStatus.NEEDS_REVIEW.value
    finding.note = (finding.note or "") + "无法在论文正文中定位该字段出处，请人工核对。"


def _build_index(document: PaperDocument) -> tuple[rules.LineIndex, bool]:
    """Index the paper's lines; page lines when the parse kept them, spans otherwise."""

    if document.pages:
        return rules.build_line_index(document.pages, []), False
    if not document.spans:
        raise MetadataError(META_INPUT_UNREADABLE)
    return rules.build_line_index([], [span.text for span in document.spans]), True


def _respect_confirmations(paper: Paper, findings: dict[str, FieldFinding]) -> None:
    """Keep the decisions the user already made instead of quietly overwriting them.

    Re-extraction is a machine pass, so it may not re-confirm anything: a field the
    user confirmed stays `confirmed` only while this pass reads the same value, and
    goes back to `needs_review` with a note when the reading changed.
    """

    for name, finding in findings.items():
        if paper.metadata_review.get(name) != ReviewStatus.CONFIRMED.value:
            continue
        if finding.missing:
            finding.review_status = ReviewStatus.NEEDS_REVIEW.value
            finding.note = (finding.note or "") + "该字段曾由人工确认，本次未能重新识别，已退回待核对。"
        elif finding.value == getattr(paper, FIELD_TARGETS[name], None):
            finding.review_status = ReviewStatus.CONFIRMED.value
        else:
            finding.review_status = ReviewStatus.NEEDS_REVIEW.value
            finding.note = (finding.note or "") + "该字段曾由人工确认，本次提取结果与确认值不同，请重新核对。"


def _write_paper(paper: Paper, findings: dict[str, FieldFinding]) -> None:
    for name, finding in findings.items():
        setattr(paper, FIELD_TARGETS[name], finding.value)
    paper.metadata_review = {name: finding.review_status for name, finding in findings.items()}
    paper.metadata_evidence_ids = {
        name: list(finding.evidence_ids) for name, finding in findings.items()
    }
    paper.updated_at = utc_now()


def _default_note(finding: FieldFinding) -> str:
    if finding.missing:
        empty = "[]" if isinstance(finding.value, list) else "null"
        return f"未识别到{FIELD_LABELS[finding.field]}，{finding.field} 返回 {empty}，需人工补录。"
    return f"{FIELD_LABELS[finding.field]}存在歧义，需人工核对。"


def _summarise(
    findings: dict[str, FieldFinding], degraded_input: bool
) -> tuple[ProcessingStatus, list[str]]:
    warnings: list[str] = []
    if degraded_input:
        warnings.append(
            "本次基于已保存的正文片段提取，缺少首页刊头与日期行，"
            "发表年份、DOI 等可能识别不到；如需完整元信息请重新上传 PDF 后再提取。"
        )
    for name in METADATA_FIELDS:
        finding = findings[name]
        if finding.clean:
            continue
        warnings.append(f"{FIELD_LABELS[name]}（{name}）：{finding.note or _default_note(finding)}")

    if all(finding.missing for finding in findings.values()):
        return ProcessingStatus.FAILED, []
    if warnings:
        return ProcessingStatus.PARTIAL, warnings
    return ProcessingStatus.COMPLETED, warnings


def extract_metadata(
    document: PaperDocument,
    *,
    doi: str | None = None,
    source_url: str | None = None,
) -> MetadataResult:
    """Extract the contract metadata for one paper and update its `Paper`.

    Machine-extracted fields land as `pending` or `needs_review`; `confirmed`
    belongs to `review.apply_review` and is never set from here.
    """

    paper = document.paper
    try:
        index, degraded = _build_index(document)
    except MetadataError as exc:
        return MetadataResult(
            status=ProcessingStatus.FAILED, paper=None, warnings=[], error=exc.error_info
        )
    if not index.lines:
        return MetadataResult(
            status=ProcessingStatus.FAILED,
            paper=None,
            warnings=[],
            error=MetadataError(META_INPUT_UNREADABLE).error_info,
        )

    registry = EvidenceRegistry(document)
    findings: dict[str, FieldFinding] = {}
    for name in METADATA_FIELDS:
        if name in ("doi", "source_url"):
            finding = _RULES[name](paper, index, provided=doi if name == "doi" else source_url)
        else:
            finding = _RULES[name](paper, index)
        _attach_evidence(finding, registry, paper)
        findings[name] = finding

    _respect_confirmations(paper, findings)
    status, warnings = _summarise(findings, degraded)
    if status is ProcessingStatus.FAILED:
        # Nothing usable at all: leave the paper untouched and report the error,
        # instead of persisting a paper full of nulls as if it had succeeded.
        return MetadataResult(
            status=ProcessingStatus.FAILED,
            paper=paper,
            findings=findings,
            error=MetadataError(META_NO_METADATA).error_info,
            spans=registry.spans,
        )

    _write_paper(paper, findings)
    return MetadataResult(
        status=status,
        paper=paper,
        findings=findings,
        warnings=warnings,
        spans=registry.spans,
        new_span_ids=[span.id for span in registry.spans if span.id not in registry.original_ids],
    )


def extract_from_parse_result(
    result: ParseResult,
    *,
    doi: str | None = None,
    source_url: str | None = None,
) -> MetadataResult:
    """Extract straight after a parse, while the page lines are still in hand."""

    if result.failed or result.paper is None:
        return MetadataResult(
            status=ProcessingStatus.FAILED,
            paper=None,
            error=result.error
            or ErrorInfo(
                code=META_INPUT_UNREADABLE,
                message="论文没有可解析的正文，无法提取元信息，请重新导入。",
                retryable=False,
            ),
        )
    return extract_metadata(
        PaperDocument(
            paper=result.paper, spans=list(result.spans), pages=list(result.pages)
        ),
        doi=doi,
        source_url=source_url,
    )


def extract_from_store(
    store: PaperStore,
    paper_id: str,
    *,
    doi: str | None = None,
    source_url: str | None = None,
) -> MetadataResult:
    """Re-extract an already imported paper without opening the file again.

    An index saved with task 3.2 has no page lines, so the body spans are indexed
    instead; the result says which fields that trade-off can cost.
    """

    try:
        item = store.require(paper_id)
    except StoreError:
        return MetadataResult(
            status=ProcessingStatus.FAILED,
            paper=None,
            error=ErrorInfo(
                code=META_PAPER_NOT_FOUND,
                message="找不到对应的论文，请确认论文属于当前课题盒子。",
                details={"paper_id": paper_id},
                retryable=False,
            ),
        )
    document = PaperDocument(paper=item.paper, spans=list(item.spans), pages=list(item.pages))
    result = extract_metadata(document, doi=doi, source_url=source_url)
    if result.new_span_ids:
        fresh = {span_id for span_id in result.new_span_ids}
        store.append_spans(paper_id, [span for span in result.spans if span.id in fresh])
    return result

