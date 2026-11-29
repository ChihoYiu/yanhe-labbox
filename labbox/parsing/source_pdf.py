"""PDF text-layer reading.

Only the mechanical part of "get text out of a PDF, page by page" lives here.
Nothing in this module interprets the text; see segment.py / parser.py for that.
"""

from __future__ import annotations

import io
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .errors import (
    EMPTY_INPUT,
    FILE_TOO_LARGE,
    PDF_CORRUPTED,
    PDF_ENCRYPTED,
    PDF_NO_TEXT_LAYER,
    PDF_PAGE_LIMIT_EXCEEDED,
    UNSUPPORTED_FORMAT,
    ParseError,
)

@contextmanager
def quiet_pypdf_recovery_logs():
    """Suppress pypdf's per-file recovery warnings while a reader is in use.

    Parsing runs with strict=False and every defect is already reported as a
    status, warning or stable error code, so the library warnings would only
    duplicate that signal at WARNING level in the application log.
    """

    logger = logging.getLogger("pypdf")
    previous = logger.level
    logger.setLevel(logging.ERROR)
    try:
        yield
    finally:
        logger.setLevel(previous)


MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_PAGES = 300

_WHITESPACE_RE = re.compile(r"[ \t  ]+")
_TRAILING_SPACE_RE = re.compile(r"[ \t]+$")


@dataclass
class PdfPage:
    """One physical page. `page_number` is 1-based, per the contract."""

    page_number: int
    lines: list[str] = field(default_factory=list)
    image_count: int = 0
    height: float | None = None
    # Runs on the first page, used only for title detection: (text, font_size).
    font_runs: list[tuple[str, float]] = field(default_factory=list)

    @property
    def has_text(self) -> bool:
        return any(line.strip() for line in self.lines)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass
class PdfSource:
    file_name: str | None
    file_size_bytes: int
    page_count: int
    pages: list[PdfPage]
    metadata_title: str | None = None

    @property
    def blank_text_pages(self) -> list[int]:
        return [page.page_number for page in self.pages if not page.has_text]

    @property
    def looks_scanned(self) -> bool:
        """No text anywhere while pages carry raster images."""

        return bool(self.pages) and all(
            not page.has_text for page in self.pages
        ) and any(page.image_count for page in self.pages)


def _clean_line(line: str) -> str:
    line = line.replace("\x00", " ").replace("­", "")
    line = _WHITESPACE_RE.sub(" ", line)
    return _TRAILING_SPACE_RE.sub("", line)


def _split_lines(text: str | None) -> list[str]:
    if not text:
        return []
    return [_clean_line(raw) for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]


def _metadata_title(reader: PdfReader) -> str | None:
    try:
        raw = reader.metadata.get("/Title") if reader.metadata else None
    except Exception:
        return None
    if not isinstance(raw, str):
        return None
    raw = _WHITESPACE_RE.sub(" ", raw).strip()
    return raw or None


def _image_count(page: Any) -> int:
    try:
        resources = page.get("/Resources")
        if resources is None:
            return 0
        resources = resources.get_object() if hasattr(resources, "get_object") else resources
        xobjects = resources.get("/XObject")
        if xobjects is None:
            return 0
        xobjects = xobjects.get_object() if hasattr(xobjects, "get_object") else xobjects
        count = 0
        for value in xobjects.values():
            try:
                obj = value.get_object() if hasattr(value, "get_object") else value
                if str(obj.get("/Subtype", "")) == "/Image":
                    count += 1
            except Exception:
                continue
        return count
    except Exception:
        return 0


def _page_height(page: Any) -> float | None:
    try:
        return float(page.mediabox.height)
    except Exception:
        return None


def _font_runs(page: Any) -> list[tuple[str, float]]:
    """Text runs with their rendered font size, for first-page title detection."""

    runs: list[tuple[str, float]] = []

    def visitor(text: str, _cm: Any, tm: Any, _font_dict: Any, font_size: float) -> None:
        if not text or not text.strip():
            return
        if not font_size or font_size <= 0:
            return
        try:
            y = float(tm[5])
            x = float(tm[4])
        except (TypeError, IndexError, ValueError):
            return
        runs.append((f"{y:.2f}\x1f{x:.2f}\x1f{font_size:.2f}\x1f{text}", font_size))

    try:
        page.extract_text(visitor_text=visitor)
    except Exception:
        return []
    return runs


def load_pdf_bytes(
    payload: bytes,
    *,
    file_name: str | None = None,
    max_bytes: int = MAX_FILE_BYTES,
    max_pages: int = MAX_PAGES,
) -> PdfSource:
    """Turn raw upload bytes into per-page text lines.

    Raises ParseError with a stable code when the file is empty, not a PDF,
    corrupt, password-protected, oversized or has no text layer at all.
    """

    if payload is None or len(payload) == 0:
        raise ParseError(EMPTY_INPUT, details={"file_name": file_name})
    if len(payload) > max_bytes:
        raise ParseError(
            FILE_TOO_LARGE,
            details={"file_name": file_name, "size_bytes": len(payload), "limit_bytes": max_bytes},
        )
    if payload[:4] != b"%PDF-" and b"%PDF-" not in payload[:1024]:
        raise ParseError(
            UNSUPPORTED_FORMAT,
            details={"file_name": file_name, "detected": _sniff(payload)},
        )

    with quiet_pypdf_recovery_logs():
        try:
            reader = PdfReader(io.BytesIO(payload), strict=False)
            if reader.is_encrypted:
                _unlock(reader, file_name)
            raw_pages = list(reader.pages)
            pages = [_read_page(index, raw_page) for index, raw_page in enumerate(raw_pages)]
            metadata_title = _metadata_title(reader)
        except ParseError:
            raise
        except PdfReadError as exc:
            raise ParseError(PDF_CORRUPTED, details=_corrupt_details(file_name, exc)) from exc
        except Exception as exc:  # pypdf surfaces bare OSError/ValueError on broken files
            raise ParseError(PDF_CORRUPTED, details=_corrupt_details(file_name, exc)) from exc

    if not pages:
        raise ParseError(PDF_CORRUPTED, details={"file_name": file_name, "reason": "no pages"})
    if len(pages) > max_pages:
        raise ParseError(
            PDF_PAGE_LIMIT_EXCEEDED,
            details={"file_name": file_name, "page_count": len(pages), "limit": max_pages},
        )

    source = PdfSource(
        file_name=file_name,
        file_size_bytes=len(payload),
        page_count=len(pages),
        pages=pages,
        metadata_title=metadata_title,
    )
    if not any(page.has_text for page in pages):
        raise ParseError(
            PDF_NO_TEXT_LAYER,
            details={
                "file_name": file_name,
                "page_count": source.page_count,
                "likely_scanned": source.looks_scanned,
                "ocr_supported": False,
            },
        )
    return source


def _unlock(reader: PdfReader, file_name: str | None) -> None:
    """Try the empty password; anything else belongs to the user, not to us."""

    try:
        unlocked = reader.decrypt("")
    except Exception as exc:
        raise ParseError(PDF_ENCRYPTED, details={"file_name": file_name}) from exc
    if not unlocked:
        raise ParseError(PDF_ENCRYPTED, details={"file_name": file_name})


def _read_page(index: int, raw_page: Any) -> PdfPage:
    number = index + 1
    try:
        lines = _split_lines(raw_page.extract_text())
    except Exception:
        # A single unreadable page must not discard the rest of the document.
        lines = []
    page = PdfPage(page_number=number, lines=lines, height=_page_height(raw_page))
    page.image_count = _image_count(raw_page)
    if number == 1:
        page.font_runs = _font_runs(raw_page)
    return page


def _corrupt_details(file_name: str | None, exc: BaseException) -> dict[str, Any]:
    reason = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    return {"file_name": file_name, "reason": reason[:200]}


def _sniff(payload: bytes) -> str:
    head = payload[:8]
    if head.startswith(b"PK\x03\x04"):
        return "zip-like (docx/odt/xlsx?)"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "ole (legacy doc/pdf?)"
    if head.startswith(b"%!PS"):
        return "postscript"
    return "unknown"
