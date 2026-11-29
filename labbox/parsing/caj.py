"""Best-effort CAJ/KDH -> PDF conversion for CNKI downloads.

CNKI's `.caj` extension is a container, not one format. The common PDF-wrapped
and KDH variants can be recovered locally; HN/C8 files are scanned layouts whose
decoder is not part of this project and are refused with an actionable message
rather than being treated as a broken PDF.

The converter only produces PDF bytes. Parsing, OCR, page limits and citation
extraction stay in the normal PDF pipeline, so a CAJ paper cannot bypass the
same checks a PDF upload goes through.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from io import BytesIO

from .caj_hn import extract_hn_pages
from .errors import CAJ_CONVERSION_FAILED, CAJ_UNSUPPORTED_FORMAT, ParseError

KDH_PASSPHRASE = b"FZHMEI"
_CAJ_MAGIC = b"CAJ"
_KDH_MAGIC = b"KDH "
_PDF_MAGIC = b"%PDF"
_EOF_MARK = b"%%EOF"


@dataclass
class CajConversion:
    pdf: bytes
    source_format: str
    warnings: list[str] = field(default_factory=list)


def convert_caj_bytes(payload: bytes, *, file_name: str | None = None) -> CajConversion:
    """Return repaired PDF bytes for a CNKI CAJ/KDH/PDF-wrapped file."""

    if not payload:
        raise ParseError(CAJ_CONVERSION_FAILED, message="CAJ 文件为空，无法转换。")
    source_format = _detect_format(payload)
    warnings: list[str] = []
    if source_format == "PDF":
        pdf = payload
        warnings.append("该 CAJ 实际是 PDF 封装格式，已直接按 PDF 解析。")
    elif source_format == "KDH":
        pdf = _extract_kdh(payload)
        warnings.append("CAJ（KDH 版式）已转换为 PDF 后解析。")
    elif source_format == "CAJ":
        pdf = _extract_caj(payload)
        warnings.append("CAJ 文件已转换为 PDF 后解析。")
    elif source_format in {"HN", "C8"}:
        pages, detected = extract_hn_pages(payload)
        pdf = _pages_to_pdf(pages)
        source_format = detected
        warnings.append(
            "CAJ（HN/C8 版式）已提取文本并生成可检索 PDF；图片/图表未包含在转换结果中。"
        )
    else:
        raise ParseError(
            CAJ_UNSUPPORTED_FORMAT,
            message="无法识别该 CAJ 文件的内部格式，请用知网客户端导出 PDF 后再上传。",
            details={"file_name": file_name},
            retryable=False,
        )

    repaired = _repair_pdf(pdf)
    if not repaired:
        raise ParseError(
            CAJ_CONVERSION_FAILED,
            message="CAJ 内容未能转换为可读取的 PDF，请用知网客户端导出 PDF 后再上传。",
            details={"format": source_format, "file_name": file_name},
            retryable=False,
        )
    return CajConversion(pdf=repaired, source_format=source_format, warnings=warnings)


def _detect_format(payload: bytes) -> str:
    if payload.startswith(_PDF_MAGIC):
        return "PDF"
    if payload.startswith(_KDH_MAGIC):
        return "KDH"
    if payload.startswith(_CAJ_MAGIC):
        return "CAJ"
    if payload.startswith(b"HN"):
        return "HN"
    if payload[:1] == b"\xc8":
        return "C8"
    return "UNKNOWN"


def _extract_kdh(payload: bytes) -> bytes:
    if len(payload) <= 254:
        raise ParseError(CAJ_CONVERSION_FAILED, message="KDH 文件过短，无法解密。")
    encrypted = payload[254:]
    decrypted = bytes(
        byte ^ KDH_PASSPHRASE[index % len(KDH_PASSPHRASE)]
        for index, byte in enumerate(encrypted)
    )
    start = decrypted.find(_PDF_MAGIC)
    end = decrypted.rfind(_EOF_MARK)
    if start < 0 or end < start:
        raise ParseError(
            CAJ_CONVERSION_FAILED,
            message="KDH 文件解密后没有找到 PDF 内容，请用知网客户端导出 PDF 后再上传。",
        )
    return decrypted[start : end + len(_EOF_MARK)]


def _extract_caj(payload: bytes) -> bytes:
    if len(payload) < 0x18:
        raise ParseError(CAJ_CONVERSION_FAILED, message="CAJ 文件头不完整，无法转换。")
    try:
        page_count = struct.unpack("<i", payload[0x10:0x14])[0]
        pointer = struct.unpack("<i", payload[0x14:0x18])[0]
        if not 1 <= page_count <= 5000 or not 0 < pointer < len(payload):
            raise ValueError
        start = struct.unpack("<i", payload[pointer : pointer + 4])[0]
    except (struct.error, ValueError):
        start = -1
    if start < 0 or start >= len(payload):
        # Some producers put the actual %PDF marker in the body without a
        # trustworthy pointer; use it only as a fallback.
        start = payload.find(_PDF_MAGIC)
    if start < 0:
        raise ParseError(
            CAJ_CONVERSION_FAILED,
            message="CAJ 文件没有可提取的 PDF 内容，请用知网客户端导出 PDF 后再上传。",
        )
    end = payload.rfind(b"endobj")
    if end < start:
        raise ParseError(
            CAJ_CONVERSION_FAILED,
            message="CAJ 文件中的 PDF 对象不完整，请用知网客户端导出 PDF 后再上传。",
        )
    pdf = payload[start : end + len(b"endobj")]
    if not pdf.startswith(_PDF_MAGIC):
        pdf = b"%PDF-1.3\r\n" + pdf
    return pdf


def _pages_to_pdf(pages: list[str]) -> bytes:
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError as exc:
            raise ParseError(
                CAJ_CONVERSION_FAILED,
                message="服务器缺少 PDF 生成组件，暂时无法转换 HN/C8 CAJ。",
            ) from exc

    document = fitz.open()
    try:
        for text in pages:
            chunks = [text[index : index + 1500] for index in range(0, len(text), 1500)] or [""]
            for chunk in chunks:
                page = document.new_page(width=595, height=842)
                if chunk.strip():
                    page.insert_textbox(
                        fitz.Rect(54, 54, 541, 788),
                        chunk,
                        fontname="china-s",
                        fontsize=9,
                        lineheight=1.35,
                    )
        return document.tobytes(garbage=4, clean=True, deflate=True)
    finally:
        document.close()


def _repair_pdf(payload: bytes) -> bytes | None:
    """Let PyMuPDF rebuild the xref, then fall back to pypdf."""

    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24
    except ImportError:
        try:
            import fitz  # older PyMuPDF
        except ImportError:
            fitz = None
    if fitz is not None:
        try:
            document = fitz.open(stream=payload, filetype="pdf")
            if document.page_count > 0:
                repaired = document.tobytes(garbage=4, clean=True, deflate=True)
                document.close()
                return repaired
            document.close()
        except Exception:  # noqa: BLE001 - fall through to pypdf
            pass

    try:
        from pypdf import PdfReader, PdfWriter

        reader = PdfReader(BytesIO(payload), strict=False)
        if len(reader.pages) == 0:
            return None
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        output = BytesIO()
        writer.write(output)
        return output.getvalue()
    except Exception:  # noqa: BLE001
        return None


__all__ = ["CajConversion", "convert_caj_bytes"]
