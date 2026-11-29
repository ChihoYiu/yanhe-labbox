"""Retrieval error codes (task 4.2).

Same rule as the parse, metadata, translation and box-scope codes: `code` is what
member A's UI compiles its switches against, `message` is user-facing Chinese and
never names a local path, another box, or another user.

Isolation failures are *not* here — they belong to task 4.1 and keep their own
codes (`BOX_CONTEXT_REQUIRED`, `BOX_ACCESS_DENIED`, `CROSS_BOX_REFERENCE`,
`INDEX_RECORD_UNSCOPED`, `INDEX_BOX_MISMATCH`) so the UI can route every
"which box is this?" problem to one place. These codes only say "the search
itself could not run".
"""

from __future__ import annotations

from typing import Any

from labbox.parsing.models import ErrorInfo

RETRIEVAL_SOURCE_UNAVAILABLE = "RETRIEVAL_SOURCE_UNAVAILABLE"
RETRIEVAL_EMPTY_QUERY = "RETRIEVAL_EMPTY_QUERY"
RETRIEVAL_CONFIG_INVALID = "RETRIEVAL_CONFIG_INVALID"
RETRIEVAL_INDEX_TEXT_MISSING = "RETRIEVAL_INDEX_TEXT_MISSING"

_DEFAULT_MESSAGES: dict[str, str] = {
    RETRIEVAL_SOURCE_UNAVAILABLE: (
        "资料索引当前不可用，本次检索未能覆盖全部资料类型，请稍后重试或让管理员重新建立索引。"
    ),
    RETRIEVAL_EMPTY_QUERY: "检索问题为空，请输入要查询的具体问题。",
    RETRIEVAL_CONFIG_INVALID: "检索参数不合法，本次检索未执行。",
    RETRIEVAL_INDEX_TEXT_MISSING: "索引记录没有可引用的正文文本，已跳过该记录，需要重新建立索引。",
}

_RETRYABLE_CODES = frozenset({RETRIEVAL_SOURCE_UNAVAILABLE})


class RetrievalError(ValueError):
    """A search that could not be served for a reason other than box scope."""

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "资料检索未能完成，请重试。")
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


def message_for_code(code: str) -> str | None:
    """The wording for a retrieval code, or `None` when the code is not ours.

    `None` rather than a default string, so `labbox.retrieval.scope.describe_code`
    can tell "not a retrieval code" from "a code we forgot to write a message for"
    and hand the scope codes to task 4.1 to explain.
    """

    return _DEFAULT_MESSAGES.get(code)


__all__ = [
    "RETRIEVAL_CONFIG_INVALID",
    "RETRIEVAL_EMPTY_QUERY",
    "RETRIEVAL_INDEX_TEXT_MISSING",
    "RETRIEVAL_SOURCE_UNAVAILABLE",
    "RetrievalError",
    "message_for_code",
]
