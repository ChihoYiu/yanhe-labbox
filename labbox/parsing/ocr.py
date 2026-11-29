"""OCR fallback for scanned PDFs using the model's image input.

The original PDF stays untouched. OCR text is marked partial and every result
carries a warning; page numbers are preserved so citations still point at the
right page.
"""

from __future__ import annotations

import base64
import os
from typing import Any

import httpx

from . import segment
from .models import (
    SCHEMA_VERSION,
    PageText,
    Paper,
    ParseResult,
    ProcessingStatus,
    new_id,
    utc_now,
)

OCR_WARNING = "该论文没有文本层，正文由模型 OCR 识别；数字、单位和引用请对照原 PDF 核对。"

_NO_TEXT_MARKERS = (
    "没有可供识别",
    "没有任何文字",
    "没有文字内容",
    "未检测到文字",
    "无法识别",
    "no text",
)


def _empty_ocr(text: str) -> bool:
    compact = "".join(text.lower().split())
    return not compact or any(marker in compact for marker in _NO_TEXT_MARKERS)


def _ocr_page(
    png: bytes, *, api_key: str, endpoint: str, model: str, timeout: float
) -> tuple[str | None, bool]:
    """Return (text, truncated); truncated means the model hit max_tokens."""
    image = base64.b64encode(png).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "请逐字识别这页论文图片中的文字，按阅读顺序输出纯文本，"
                            "保留段落换行；不要解释、不要总结、不要添加图片中不存在的内容。"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image}"},
                    },
                ],
            }
        ],
        "temperature": 0,
        "max_tokens": 4096,
    }
    try:
        response = httpx.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout,
            trust_env=False,
        )
    except httpx.HTTPError:
        return None, False
    if response.status_code >= 400:
        return None, False
    try:
        body = response.json()
        choice = body["choices"][0]
        text = str(choice["message"]["content"] or "")
        return text, choice.get("finish_reason") == "length"
    except (ValueError, KeyError, IndexError, TypeError):
        return None, False


def ocr_pdf_bytes(
    payload: bytes,
    *,
    box_id: str,
    file_name: str | None,
    file_ref: str | None,
    file_size: int,
    api_key: str,
    base_url: str,
    model: str,
    timeout: float = 120.0,
    max_pages: int = 20,
    dpi: int = 144,
) -> ParseResult | None:
    """Return a partial ParseResult, or None when OCR cannot run."""

    if not api_key:
        return None
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # older PyMuPDF
        except ImportError:
            return None

    endpoint = (base_url or "https://api.deepseek.com").rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    try:
        document = fitz.open(stream=payload, filetype="pdf")
    except Exception:
        return None

    pages: list[tuple[int, list[str]]] = []
    failed_pages: list[int] = []
    truncated_pages: list[int] = []
    try:
        for index, page in enumerate(document):
            page_number = index + 1
            if index >= max_pages:
                failed_pages.append(page_number)
                break
            pixmap = page.get_pixmap(dpi=dpi)
            text, truncated = _ocr_page(
                pixmap.tobytes("png"),
                api_key=api_key,
                endpoint=endpoint,
                model=model,
                timeout=timeout,
            )
            if text is None:
                failed_pages.append(page_number)
                pages.append((page_number, []))
                continue
            if _empty_ocr(text):
                pages.append((page_number, []))
                continue
            if truncated:
                truncated_pages.append(page_number)
            lines = [line.strip() for line in text.replace("\r", "\n").split("\n")]
            pages.append((page_number, [line for line in lines if line]))
    finally:
        document.close()

    source_lines, _dropped = segment.lines_from_pdf_lines(pages)
    blocks = segment.segment_blocks(source_lines)
    body = segment.body_blocks(blocks)
    if not body:
        return None

    first_line = next((line.text for line in source_lines if line.text.strip()), None)
    title = segment.title_from_first_line(
        [segment.SourceLine(text=first_line or "", page=pages[0][0] if pages else None)]
    )
    abstract = segment.detect_abstract(blocks)
    language = segment.detect_language(
        " ".join([title or "", abstract or "", body[0].text])
    )
    warnings = [OCR_WARNING]
    if failed_pages:
        warnings.append(
            f"第 {', '.join(str(page) for page in failed_pages[:5])} 页 OCR 未完成，正文可能不完整。"
        )
    if truncated_pages:
        warnings.append(
            f"第 {', '.join(str(page) for page in truncated_pages[:5])} 页 OCR 输出达到长度上限，可能被截断，请对照原 PDF。"
        )
    paper = Paper(
        id=new_id(),
        box_id=box_id,
        schema_version=SCHEMA_VERSION,
        title=title or file_name,
        abstract=abstract,
        language=language,
        source_type="pdf_upload",
        file_name=file_name,
        file_size_bytes=file_size,
        file_ref=file_ref,
        processing_status=ProcessingStatus.PARTIAL.value,
        warnings=warnings,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    spans = segment.build_spans(
        paper_id=paper.id,
        box_id=box_id,
        blocks=body,
        created_at=paper.created_at,
        language=language,
    )
    return ParseResult(
        status=ProcessingStatus.PARTIAL,
        paper=paper,
        spans=spans,
        warnings=warnings,
        pages=[PageText(page_number=page, lines=lines) for page, lines in pages],
    )
