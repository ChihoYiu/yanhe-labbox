"""Paper parsing entry points: PDF upload and pasted plain text.

Produces contract objects (`Paper` + `EvidenceSpan[]`) plus a
`processing_status` of completed / partial / failed and user-facing `warnings`.
No OCR, no translation, no DOI/URL full-text fetching, no experiment extraction.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from labbox.doi import extract_doi, normalize_doi

from . import segment
from .errors import (
    EMPTY_INPUT,
    INPUT_READ_FAILED,
    NO_USABLE_CONTENT,
    UNSUPPORTED_FORMAT,
    ParseError,
)
from .models import (
    SCHEMA_VERSION,
    EvidenceSpan,
    PageText,
    Paper,
    ParseResult,
    ProcessingStatus,
    new_id,
    utc_now,
)
from .source_pdf import PdfSource, load_pdf_bytes

MIN_PASTED_CHARS = 40


def parse_pdf_bytes(
    payload: bytes,
    *,
    box_id: str,
    file_name: str | None = None,
    file_ref: str | None = None,
    source_url: str | None = None,
    doi: str | None = None,
) -> ParseResult:
    """Parse an uploaded PDF. Never raises for a bad file: failures come back as
    `processing_status=failed` with an `ErrorInfo`.

    `box_id` is mandatory — a parse with no project box would produce material no
    one may retrieve. Whether the box *exists* and the caller may use it is the
    request layer's check (`labbox.boxscope.context.resolve_box_context`).
    """

    try:
        scoped_box_id = _require_box_id(box_id)
        source = load_pdf_bytes(payload, file_name=file_name)
    except ParseError as exc:
        return _failure(exc)
    return _parse_pdf_source(
        source,
        box_id=scoped_box_id,
        file_ref=file_ref,
        source_url=source_url,
        doi=doi,
    )


def parse_pdf_file(
    path: str | Path,
    *,
    box_id: str,
    source_url: str | None = None,
    doi: str | None = None,
) -> ParseResult:
    file_path = Path(path)
    if not file_path.is_file():
        return _failure(
            ParseError(
                UNSUPPORTED_FORMAT,
                message="找不到要解析的文件，请重新选择 PDF 文件。",
                details={"file_name": file_path.name},
            )
        )
    try:
        payload = file_path.read_bytes()
    except OSError as exc:
        return _failure(
            ParseError(
                INPUT_READ_FAILED,
                details={"file_name": file_path.name, "reason": exc.__class__.__name__},
            )
        )
    return parse_pdf_bytes(
        payload,
        box_id=box_id,
        file_name=file_path.name,
        file_ref=file_path.name,
        source_url=source_url,
        doi=doi,
    )


def parse_pasted_text(
    raw_text: str,
    *,
    box_id: str,
    source_url: str | None = None,
    doi: str | None = None,
) -> ParseResult:
    """Parse text the user pasted. Positions use `paragraph_index`; pages stay null."""

    try:
        scoped_box_id = _require_box_id(box_id)
        if not raw_text or not raw_text.strip():
            raise ParseError(EMPTY_INPUT, details={"source_type": "pasted_text"})
        if len(raw_text.strip()) < MIN_PASTED_CHARS:
            raise ParseError(
                NO_USABLE_CONTENT,
                message="粘贴的正文过短，无法形成可用的检索片段，请粘贴完整的论文正文或摘要。",
                details={"source_type": "pasted_text", "character_count": len(raw_text.strip())},
            )
    except ParseError as exc:
        return _failure(exc)

    lines = segment.lines_from_pasted_text(raw_text)
    blocks = segment.segment_blocks(lines)
    body = segment.body_blocks(blocks)
    if not body:
        return _failure(
            ParseError(
                NO_USABLE_CONTENT,
                details={"source_type": "pasted_text"},
            )
        )

    title = segment.title_from_first_line(lines)
    abstract = segment.detect_abstract(blocks)
    text_for_language = " ".join([title or "", abstract or "", body[0].text])
    language = segment.detect_language(text_for_language)

    paper = Paper(
        id=new_id(),
        box_id=scoped_box_id,
        schema_version=SCHEMA_VERSION,
        title=title,
        abstract=abstract,
        language=language,
        source_type="pasted_text",
        source_url=source_url,
        doi=_clean_doi(doi) or _doi_in_text(raw_text),
        file_name=None,
        file_size_bytes=len(raw_text.encode("utf-8")),
        file_ref=None,
    )
    spans = segment.build_spans(
        paper_id=paper.id,
        box_id=scoped_box_id,
        blocks=body,
        created_at=paper.created_at,
        language=language,
    )
    return _finalize(
        paper=paper,
        spans=spans,
        title=title,
        abstract=abstract,
        blank_pages=(),
        pages=[PageText(page_number=None, lines=raw_text.split("\n"))],
    )


def _parse_pdf_source(
    source: PdfSource,
    *,
    box_id: str,
    file_ref: str | None,
    source_url: str | None,
    doi: str | None,
) -> ParseResult:
    pages = [(page.page_number, page.lines) for page in source.pages]
    page_texts = [PageText(page_number=page.page_number, lines=list(page.lines)) for page in source.pages]
    edge_noise = segment.running_edge_noise(pages, source.page_count)
    lines, _dropped = segment.lines_from_pdf_lines(pages, edge_noise)
    blocks = segment.segment_blocks(lines)
    body = segment.body_blocks(blocks)

    title = segment.title_from_metadata(source.metadata_title, source.file_name)
    if title is None and source.pages:
        first_page = source.pages[0]
        title = segment.title_from_font_runs(first_page.font_runs, first_page.height)

    abstract = segment.detect_abstract(blocks)
    full_text = "\n".join(page.text for page in source.pages)
    language = segment.detect_language(
        " ".join([title or "", abstract or "", body[0].text if body else ""])
    )

    paper = Paper(
        id=new_id(),
        box_id=box_id,
        schema_version=SCHEMA_VERSION,
        title=title,
        abstract=abstract,
        language=language,
        source_type="pdf_upload",
        source_url=source_url,
        doi=_clean_doi(doi) or _doi_in_text(full_text),
        file_name=source.file_name,
        file_size_bytes=source.file_size_bytes,
        file_ref=file_ref,
    )
    spans = segment.build_spans(
        paper_id=paper.id,
        box_id=box_id,
        blocks=body,
        created_at=paper.created_at,
        language=language,
    )
    return _finalize(
        paper=paper,
        spans=spans,
        title=title,
        abstract=abstract,
        blank_pages=source.blank_text_pages,
        pages=page_texts,
    )


def _finalize(
    *,
    paper: Paper,
    spans: list[EvidenceSpan],
    title: str | None,
    abstract: str | None,
    blank_pages: Any,
    pages: list[PageText] | None = None,
) -> ParseResult:
    """Decide completed / partial / failed and write the matching warnings."""

    if not spans or not any(span.text.strip() for span in spans):
        return _failure(
            ParseError(
                NO_USABLE_CONTENT,
                details={"file_name": paper.file_name, "source_type": paper.source_type},
            )
        )

    warnings: list[str] = []
    if title is None:
        warnings.append("未能可靠识别论文标题，title 返回 null。")
    if abstract is None:
        warnings.append("未找到明确的 Abstract／摘要 段落，abstract 返回 null。")
    blank = sorted({int(page) for page in blank_pages})
    if blank:
        warnings.append(
            "以下页未提取到文本层，可能为图片或扫描件，对应正文缺失：第 "
            + "、".join(str(page) for page in blank)
            + " 页。当前版本不支持 OCR。"
        )
    unpaged = sum(1 for span in spans if span.page_start is None)
    if unpaged and paper.source_type == "pdf_upload":
        warnings.append(f"有 {unpaged} 个片段未拿到页码，仅能按 paragraph_index 定位。")

    status = ProcessingStatus.PARTIAL if warnings else ProcessingStatus.COMPLETED
    paper.processing_status = status.value
    paper.warnings = warnings
    paper.updated_at = utc_now()
    return ParseResult(
        status=status,
        paper=paper,
        spans=spans,
        warnings=warnings,
        pages=pages or [],
    )


def _failure(exc: ParseError) -> ParseResult:
    """Failed means no paper object is handed back: an empty success is a lie."""

    return ParseResult(
        status=ProcessingStatus.FAILED,
        paper=None,
        spans=[],
        warnings=[],
        error=exc.error_info,
    )


def _clean_doi(value: str | None) -> str | None:
    if not value:
        return None
    return normalize_doi(value) or value.strip().rstrip(".")


def _require_box_id(box_id: str | None) -> str:
    """The parse entry points refuse a request with no project box.

    Task 4.1's rule: an unscoped write would produce material that no retrieval
    path may serve, so the box id is validated (and trimmed) here and the
    `Paper` / `EvidenceSpan` objects are built from the validated value. The
    failure carries task 4.1's `BOX_CONTEXT_REQUIRED` code so the UI can handle
    "no box selected" the same way wherever it happens.
    """

    # Local import: `labbox.boxscope` reads through `labbox.parsing`, so the two
    # packages must not import each other at module level.
    from labbox.boxscope.context import normalize_box_id
    from labbox.boxscope.errors import box_context_error

    scoped = normalize_box_id(box_id)
    if scoped:
        return scoped
    refusal = box_context_error(box_id)
    raise ParseError(refusal.code, message=refusal.message, details=refusal.details, retryable=False)


def _doi_in_text(text: str) -> str | None:
    return extract_doi(text)
