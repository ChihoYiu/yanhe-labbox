"""Stable parse error codes.

`code` is what member A's UI switches on, so treat the values as an API: add new
ones freely, never repurpose an existing value. Messages are user-facing Chinese
and must not leak server paths.
"""

from __future__ import annotations

from typing import Any

from .models import ErrorInfo

UNSUPPORTED_FORMAT = "PARSE_UNSUPPORTED_FORMAT"
EMPTY_INPUT = "PARSE_EMPTY_INPUT"
FILE_TOO_LARGE = "PARSE_FILE_TOO_LARGE"
PDF_CORRUPTED = "PARSE_PDF_CORRUPTED"
PDF_ENCRYPTED = "PARSE_PDF_ENCRYPTED"
PDF_NO_TEXT_LAYER = "PARSE_PDF_NO_TEXT_LAYER"
PDF_PAGE_LIMIT_EXCEEDED = "PARSE_PDF_PAGE_LIMIT_EXCEEDED"
NO_USABLE_CONTENT = "PARSE_NO_USABLE_CONTENT"
INPUT_READ_FAILED = "PARSE_INPUT_READ_FAILED"
CAJ_UNSUPPORTED_FORMAT = "PARSE_CAJ_UNSUPPORTED_FORMAT"
CAJ_CONVERSION_FAILED = "PARSE_CAJ_CONVERSION_FAILED"

SCANNED_PDF_MESSAGE = (
    "该 PDF 未检测到可提取文本，可能是扫描件；当前版本不支持 OCR，"
    "请上传可搜索 PDF 或粘贴正文。"
)

_RETRYABLE_CODES = frozenset({INPUT_READ_FAILED})

_DEFAULT_MESSAGES: dict[str, str] = {
    UNSUPPORTED_FORMAT: "无法识别该文件格式，请上传 PDF 或直接粘贴论文正文。",
    EMPTY_INPUT: "内容为空，没有可解析的文本，请上传 PDF 或粘贴论文正文。",
    FILE_TOO_LARGE: "文件过大，已停止解析，请拆分后重试。",
    PDF_CORRUPTED: "PDF 文件已损坏或结构不完整，无法读取，请重新下载后上传。",
    PDF_ENCRYPTED: "该 PDF 已加密，当前版本无法解析，请上传解除密码后的文件。",
    PDF_NO_TEXT_LAYER: SCANNED_PDF_MESSAGE,
    PDF_PAGE_LIMIT_EXCEEDED: "PDF 页数超出当前版本的处理上限，请拆分后重试。",
    NO_USABLE_CONTENT: "解析后没有获得可用的正文片段，请检查上传内容是否为论文正文。",
    INPUT_READ_FAILED: "读取文件失败，请稍后重试。",
    CAJ_UNSUPPORTED_FORMAT: (
        "该 CAJ 使用 HN/C8 版式，但没有提取到可检索文本层；"
        "请在知网客户端导出 PDF 后再上传。"
    ),
    CAJ_CONVERSION_FAILED: (
        "CAJ 文件转换失败；请在知网客户端导出 PDF 后再上传。"
    ),
}


class ParseError(Exception):
    """Raised by the parser for inputs that cannot produce a usable result."""

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "解析失败，请重试。")
        self.details = details
        self.retryable = (
            code in _RETRYABLE_CODES if retryable is None else retryable
        )
        super().__init__(self.message)

    @property
    def error_info(self) -> ErrorInfo:
        return ErrorInfo(
            code=self.code,
            message=self.message,
            details=self.details,
            retryable=self.retryable,
        )

    def to_dict(self) -> dict[str, Any]:
        return self.error_info.to_dict()
