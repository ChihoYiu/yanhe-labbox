"""Task 3.2 — PDF / plain-text parsing for LabBox paper imports.

Public surface for the UI layer:

    from labbox.parsing import parse_pdf_file, parse_pasted_text, PaperStore, search_box

Every entry point returns a `ParseResult` whose `status` is one of
`completed` / `partial` / `failed`, mirroring docs/数据结构与接口字段约定.md.
"""

from __future__ import annotations

from .errors import (
    EMPTY_INPUT,
    FILE_TOO_LARGE,
    INPUT_READ_FAILED,
    NO_USABLE_CONTENT,
    PDF_CORRUPTED,
    PDF_ENCRYPTED,
    PDF_NO_TEXT_LAYER,
    PDF_PAGE_LIMIT_EXCEEDED,
    SCANNED_PDF_MESSAGE,
    UNSUPPORTED_FORMAT,
    ParseError,
)
from .models import (
    SCHEMA_VERSION,
    EvidenceSpan,
    ErrorInfo,
    Paper,
    ParseResult,
    ProcessingStatus,
    async_response,
)
from .parser import parse_pdf_bytes, parse_pdf_file, parse_pasted_text
from .search import SearchHit, search_box
from .store import PaperStore, StoreError

__all__ = [
    "SCHEMA_VERSION",
    "EvidenceSpan",
    "ErrorInfo",
    "Paper",
    "ParseResult",
    "ParseError",
    "PaperStore",
    "ProcessingStatus",
    "SearchHit",
    "StoreError",
    "async_response",
    "parse_pdf_bytes",
    "parse_pdf_file",
    "parse_pasted_text",
    "search_box",
    "EMPTY_INPUT",
    "FILE_TOO_LARGE",
    "INPUT_READ_FAILED",
    "NO_USABLE_CONTENT",
    "PDF_CORRUPTED",
    "PDF_ENCRYPTED",
    "PDF_NO_TEXT_LAYER",
    "PDF_PAGE_LIMIT_EXCEEDED",
    "SCANNED_PDF_MESSAGE",
    "UNSUPPORTED_FORMAT",
]
