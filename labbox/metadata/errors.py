"""Stable metadata error codes (task 3.3).

Same rule as the parse codes: `code` is the switch member A's UI compiles
against, `message` is user-facing Chinese and never mentions local paths.
"""

from __future__ import annotations

from typing import Any

from labbox.parsing.errors import ParseError

META_NO_METADATA = "META_NO_METADATA"
META_INPUT_UNREADABLE = "META_INPUT_UNREADABLE"
META_PAPER_NOT_FOUND = "META_PAPER_NOT_FOUND"
META_REVIEW_INVALID = "META_REVIEW_INVALID"

_DEFAULT_MESSAGES: dict[str, str] = {
    META_NO_METADATA: "未能从论文中识别出任何可用的元信息，请补充标题、作者等信息或粘贴更完整的论文首页。",
    META_INPUT_UNREADABLE: "论文文本不可读，无法提取元信息，请先重新导入该论文。",
    META_PAPER_NOT_FOUND: "找不到对应的论文，请确认论文属于当前课题盒子。",
    META_REVIEW_INVALID: "该元信息字段还不能标记为已确认，请先补全内容。",
}


class MetadataError(ParseError):
    """Raised when a metadata request cannot produce a usable result."""

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(
            code,
            message=message or _DEFAULT_MESSAGES.get(code, "元信息提取失败，请重试。"),
            details=details,
            retryable=retryable,
        )
