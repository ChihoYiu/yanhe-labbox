"""Stable translation error codes.

Same rule as `labbox.parsing.errors`: `code` is the API member A's UI switches
on, so never repurpose a value. Messages are user-facing Chinese and must not
carry model-service bodies, endpoints or credentials.
"""

from __future__ import annotations

from typing import Any

from ..parsing.models import ErrorInfo

# Request-level rejections (retrying the same request cannot change the outcome).
TARGET_LANGUAGE_REQUIRED = "TRANSLATE_TARGET_LANGUAGE_REQUIRED"
UNSUPPORTED_TARGET_LANGUAGE = "TRANSLATE_UNSUPPORTED_TARGET_LANGUAGE"
TARGET_EQUALS_SOURCE = "TRANSLATE_TARGET_EQUALS_SOURCE"
PAPER_NOT_FOUND = "TRANSLATE_PAPER_NOT_FOUND"
NO_CONTENT = "TRANSLATE_NO_CONTENT"

# Per-segment failures (worth a retry).
CLIENT_UNAVAILABLE = "TRANSLATE_CLIENT_UNAVAILABLE"
CLIENT_FAILED = "TRANSLATE_CLIENT_FAILED"
EMPTY_RESULT = "TRANSLATE_EMPTY_RESULT"
MAPPING_MISMATCH = "TRANSLATE_MAPPING_MISMATCH"
OUTPUT_SUSPECT_LENGTH = "TRANSLATE_OUTPUT_SUSPECT_LENGTH"
OUTPUT_NOT_TRANSLATED = "TRANSLATE_OUTPUT_NOT_TRANSLATED"

# Write-back guards.
LANGUAGE_CONFLICT = "TRANSLATE_LANGUAGE_CONFLICT"

# Task-level summary used when nothing came back usable.
NO_USABLE_OUTPUT = "TRANSLATE_NO_USABLE_OUTPUT"

CLIENT_UNAVAILABLE_MESSAGE = "翻译服务暂时不可用，请稍后重试。"
LANGUAGE_CONFLICT_MESSAGE = "该片段已有其他语言的译文，为保留原译文本次没有覆盖。"

_RETRYABLE_CODES = frozenset(
    {
        CLIENT_UNAVAILABLE,
        CLIENT_FAILED,
        EMPTY_RESULT,
        MAPPING_MISMATCH,
        OUTPUT_SUSPECT_LENGTH,
        OUTPUT_NOT_TRANSLATED,
        NO_USABLE_OUTPUT,
    }
)

_DEFAULT_MESSAGES: dict[str, str] = {
    TARGET_LANGUAGE_REQUIRED: "请先指定目标语言，系统不会自行猜测要翻译成哪种语言。",
    UNSUPPORTED_TARGET_LANGUAGE: "暂不支持该目标语言，请从可用语言列表中选择。",
    TARGET_EQUALS_SOURCE: "所选目标语言与原文语言相同，无需翻译，请选择其他语言。",
    PAPER_NOT_FOUND: "在当前课题盒子内找不到该论文，请确认论文已导入本盒子。",
    NO_CONTENT: "该论文没有可翻译的正文片段，请先完成论文解析。",
    CLIENT_UNAVAILABLE: CLIENT_UNAVAILABLE_MESSAGE,
    CLIENT_FAILED: "翻译服务返回错误，本段未翻译成功，可以稍后重试。",
    EMPTY_RESULT: "翻译服务返回空内容，本段未写入译文，可以重试。",
    MAPPING_MISMATCH: "翻译服务返回的段落与请求不一致，本批未写入译文，可以重试。",
    OUTPUT_SUSPECT_LENGTH: "译文长度异常，疑似被截断，本段未写入译文，可以重试。",
    OUTPUT_NOT_TRANSLATED: "译文语言与目标语言不一致，本段未写入译文，可以重试。",
    LANGUAGE_CONFLICT: LANGUAGE_CONFLICT_MESSAGE,
    NO_USABLE_OUTPUT: "本次翻译没有得到有效译文，请检查翻译服务后重试。",
}


class TranslationError(Exception):
    """A failure that can be reported as `ErrorInfo`.

    Raised by the service for rejected requests and by translation clients for
    upstream problems. Only `code`, `message` and safe `details` reach the UI:
    an arbitrary client exception is wrapped with `CLIENT_UNAVAILABLE` so that
    provider error text (URLs, keys, quota messages) never leaks out.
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
        self.message = message or _DEFAULT_MESSAGES.get(code, "翻译失败，请稍后重试。")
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


def as_error_info(exc: Exception, *, fallback_code: str = CLIENT_UNAVAILABLE) -> ErrorInfo:
    """Turn anything a client raised into a safe, user-readable `ErrorInfo`."""

    if isinstance(exc, TranslationError):
        return exc.error_info
    return TranslationError(
        fallback_code,
        details={"reason": exc.__class__.__name__},
    ).error_info


def is_retryable(error: ErrorInfo | None) -> bool:
    return bool(error and error.retryable)
