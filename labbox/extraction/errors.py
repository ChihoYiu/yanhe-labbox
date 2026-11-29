"""Stable extraction error codes (task 3.6).

Same contract as the parser / metadata / box codes: `code` is what the UI
switches on, `message` is user-facing Chinese, `details` carries identifiers and
counts only — never a server path, and never a hint about another box's
holdings.

Box problems are not reinvented here: a missing request scope answers
`BOX_CONTEXT_REQUIRED` and a paper that is unknown or belongs to another box
answers `CROSS_BOX_REFERENCE`, both from `labbox.boxscope.errors` (task 4.1), so
"no box selected" and "not your object" look the same wherever they happen.
"""

from __future__ import annotations

from typing import Any

from ..parsing.models import ErrorInfo

INPUT_UNREADABLE = "EXTRACT_INPUT_UNREADABLE"
NO_EXPERIMENT_INFO = "EXTRACT_NO_EXPERIMENT_INFO"

_DEFAULT_MESSAGES: dict[str, str] = {
    INPUT_UNREADABLE: "这篇论文没有可引用的正文片段，无法提取实验信息；请先重新解析论文，"
    "或粘贴论文正文后再试。",
    NO_EXPERIMENT_INFO: "在论文正文片段中未找到可核对的实验对象、材料、方法、参数或结果，"
    "未生成实验信息记录。",
}

_RETRYABLE_CODES = frozenset({INPUT_UNREADABLE})


class ExtractionError(Exception):
    """Raised when extraction cannot produce any usable record."""

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "实验信息提取失败，请重试。")
        self.details = details
        self.retryable = code in _RETRYABLE_CODES if retryable is None else retryable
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


def cross_box_error(paper_id: str | None) -> ExtractionError:
    """One answer for "no such paper" and "paper of another box".

    Reporting them apart would let a caller probe ids and learn which papers a
    box holds, so both use task 4.1's `CROSS_BOX_REFERENCE` wording.
    """

    from ..boxscope.errors import CROSS_BOX_REFERENCE, CROSS_BOX_REFERENCE_MESSAGE

    details = {"paper_id": paper_id} if paper_id else None
    return ExtractionError(
        CROSS_BOX_REFERENCE,
        message=CROSS_BOX_REFERENCE_MESSAGE,
        details=details,
        retryable=False,
    )


def box_context_error(box_id: Any) -> ExtractionError:
    """Wrap task 4.1's refusal for a request without a usable `box_id`."""

    from ..boxscope.errors import box_context_error as scope_refusal

    refusal = scope_refusal(box_id)
    return ExtractionError(
        refusal.code,
        message=refusal.message,
        details=refusal.details,
        retryable=False,
    )
