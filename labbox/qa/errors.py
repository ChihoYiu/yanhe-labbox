"""Stable question-answering error codes (task 4.3).

Same rule as the parse / translation / box-scope codes: `code` is what member A's
UI switches on, `message` is user-facing Chinese and never carries model-service
bodies, prompt text, another box's name or a local path.

Box-scope failures are *not* redefined here: `BOX_CONTEXT_REQUIRED` and
`ANSWER_EVIDENCE_OUT_OF_BOX` come from `labbox.boxscope.errors`, so a request that
is refused for its box scope answers with the one code the isolation task owns.
Everything below is about grounding — whether an answer may stand on the evidence
it cites.
"""

from __future__ import annotations

from typing import Any

from labbox.boxscope.errors import (
    ANSWER_EVIDENCE_OUT_OF_BOX,
    BOX_CONTEXT_REQUIRED,
    BoxScopeError,
)
from labbox.parsing.models import ErrorInfo

# --- request-level rejections (retrying the same request cannot help) --------

ANSWER_TYPE_UNKNOWN = "QA_ANSWER_TYPE_UNKNOWN"
QUESTION_EMPTY = "QA_QUESTION_EMPTY"

# --- upstream failures (retryable) -------------------------------------------

RETRIEVAL_FAILED = "QA_RETRIEVAL_FAILED"
ANSWER_CLIENT_UNAVAILABLE = "QA_ANSWER_CLIENT_UNAVAILABLE"
ANSWER_CLIENT_FAILED = "QA_ANSWER_CLIENT_FAILED"
ANSWER_CLIENT_EMPTY = "QA_ANSWER_CLIENT_EMPTY_RESULT"

# --- grounding gate (the answer was intercepted before saving) ---------------

GROUNDING_FAILED = "QA_GROUNDING_FAILED"
CITATION_EVIDENCE_UNKNOWN = "QA_CITATION_EVIDENCE_UNKNOWN"
CITATION_QUOTE_NOT_IN_SOURCE = "QA_CITATION_QUOTE_NOT_IN_SOURCE"
CLAIM_NOT_GROUNDED = "QA_CLAIM_NOT_GROUNDED"
CLAIM_NUMBER_UNSUPPORTED = "QA_CLAIM_NUMBER_UNSUPPORTED"
CLAIM_CONTRADICTS_CITATION = "QA_CLAIM_CONTRADICTS_CITED_SOURCE"
SYNTHESIS_NEEDS_SOURCES = "QA_SYNTHESIS_NEEDS_MULTIPLE_SOURCES"
SUGGESTION_MASKED_AS_FACT = "QA_SUGGESTION_MASKED_AS_FACT"
CLAIM_KIND_SOURCE_MISMATCH = "QA_CLAIM_KIND_SOURCE_MISMATCH"

# Non-paper sources are validated against their own record, not `PaperStore`.
SOURCE_RESOLVER_MISSING = "QA_SOURCE_RESOLVER_MISSING"

_RETRYABLE_CODES = frozenset(
    {
        RETRIEVAL_FAILED,
        ANSWER_CLIENT_UNAVAILABLE,
        ANSWER_CLIENT_FAILED,
        ANSWER_CLIENT_EMPTY,
        GROUNDING_FAILED,
    }
)

# Codes the grounding gate can raise. The UI switches on these together: they all
# mean "the draft did not match its evidence", so they share one retry entry and
# one explanation, without pretending the answer was produced.
GROUNDING_CODES = frozenset(
    {
        GROUNDING_FAILED,
        CITATION_EVIDENCE_UNKNOWN,
        CITATION_QUOTE_NOT_IN_SOURCE,
        CLAIM_NOT_GROUNDED,
        CLAIM_NUMBER_UNSUPPORTED,
        CLAIM_CONTRADICTS_CITATION,
        SYNTHESIS_NEEDS_SOURCES,
        SUGGESTION_MASKED_AS_FACT,
        CLAIM_KIND_SOURCE_MISMATCH,
    }
)

_DEFAULT_MESSAGES: dict[str, str] = {
    ANSWER_TYPE_UNKNOWN: "未知的回答类型，本次未生成回答。",
    QUESTION_EMPTY: "问题为空，本次没有检索盒内资料。",
    RETRIEVAL_FAILED: "课题盒子内检索未能完成，本次没有生成回答，请稍后重试。",
    ANSWER_CLIENT_UNAVAILABLE: "回答服务暂时不可用，本次没有生成回答，请稍后重试。",
    ANSWER_CLIENT_FAILED: "回答服务本次调用失败，未生成可保存的回答，可以重试。",
    ANSWER_CLIENT_EMPTY: "回答服务没有返回内容，本次没有生成回答，可以重试。",
    GROUNDING_FAILED: (
        "回答与所引资料不一致，已在保存前拦截；可以重试，或换个更具体的问题。"
    ),
    CITATION_EVIDENCE_UNKNOWN: "引用指向了本次检索之外的资料，该引用未被采用。",
    CITATION_QUOTE_NOT_IN_SOURCE: "引用文字与资料原文不一致，该引用未被采用。",
    CLAIM_NOT_GROUNDED: "该说法在它所引用原文中没有足够依据，未写入回答。",
    CLAIM_NUMBER_UNSUPPORTED: "该说法中的数值在它所引用的原文里找不到，未写入回答。",
    CLAIM_CONTRADICTS_CITATION: "该说法与它所引用的原文数值不一致，未写入回答。",
    SYNTHESIS_NEEDS_SOURCES: "归纳类说法需要引用两个及以上来源，未写入回答。",
    SUGGESTION_MASKED_AS_FACT: "建议被写成了论文结论，已改写或剔除，不会作为事实呈现。",
    CLAIM_KIND_SOURCE_MISMATCH: (
        "说法的类型与所引用资料的类型不一致（论文事实须有论文依据，盒内记录须来自笔记等非论文资料），"
        "该说法未写入回答。"
    ),
    SOURCE_RESOLVER_MISSING: "该来源类型没有可回查的读取入口，相关引用未被采用。",
    ANSWER_EVIDENCE_OUT_OF_BOX: "回答引用了其他课题盒子的资料，相关引用已丢弃。",
    BOX_CONTEXT_REQUIRED: "请求缺少课题盒子范围，已停止处理；请先选择课题盒子再重试。",
}


class AnswerError(ValueError):
    """A QA failure that can be reported as `ErrorInfo`.

    Raised by the service for refused requests and by answer clients for upstream
    problems. A client that raises anything other than `AnswerError` is reported as
    `ANSWER_CLIENT_UNAVAILABLE`, so provider text (endpoints, keys, quota notices)
    never reaches the UI.
    """

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "回答生成未完成，请稍后重试。")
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


def as_error_info(exc: BaseException) -> ErrorInfo:
    """Sanitise whatever a client or retrieval provider raised into `ErrorInfo`."""

    if isinstance(exc, AnswerError):
        return exc.error_info
    if isinstance(exc, BoxScopeError):
        return exc.error_info
    return AnswerError(
        ANSWER_CLIENT_UNAVAILABLE,
        details={"reason": type(exc).__name__},
    ).error_info


# --- non-fatal reasons, used in `verification` diagnostics -------------------

DROP_OUT_OF_BOX = "out_of_box"
DROP_UNKNOWN_EVIDENCE = "unknown_evidence"
DROP_QUOTE_NOT_VERBATIM = "quote_not_in_source"
DROP_WEAK_RELEVANCE = "weak_relevance"
DROP_NO_RESOLVER = "no_resolver"

_DROP_MESSAGES: dict[str, str] = {
    DROP_OUT_OF_BOX: "该资料属于其他课题盒子，已从回答与引用中剔除。",
    DROP_UNKNOWN_EVIDENCE: "引用 ID 不在本次检索结果中，已剔除。",
    DROP_QUOTE_NOT_VERBATIM: "引用文字与原文不一致，已剔除。",
    DROP_WEAK_RELEVANCE: "相关度不足，未作为依据使用。",
    DROP_NO_RESOLVER: "该来源类型当前不可回查，已剔除。",
}


def drop_reason_message(reason: str) -> str:
    return _DROP_MESSAGES.get(reason, "该引用未通过依据校验，已剔除。")


def message_for(code: str) -> str:
    """User-facing wording for a code, used by the gate when it refuses a claim."""

    return _DEFAULT_MESSAGES.get(code, "该内容未通过依据校验，未写入回答。")
