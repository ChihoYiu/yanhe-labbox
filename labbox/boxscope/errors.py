"""Stable box-isolation error codes for task 4.1 (盒子资料隔离).

Same rule as the parse / metadata / translation codes: `code` is what member A's
UI switches on, `message` is user-facing Chinese and never names another box,
another user or a local path.

Two families of codes deliberately refuse to distinguish things a caller must not
learn:

* `BOX_NOT_FOUND` and `BOX_ACCESS_DENIED` carry the same wording, so walking a
  list of ids cannot enumerate which boxes exist;
* `CROSS_BOX_REFERENCE` is what a foreign object id and a genuinely missing id
  both answer with, so probing ids cannot read another box's metadata.

`labbox.boxes.errors` re-exports this module: one vocabulary, two import paths.
"""

from __future__ import annotations

from typing import Any

from labbox.parsing.models import ErrorInfo

# --- request scope -----------------------------------------------------------

BOX_CONTEXT_REQUIRED = "BOX_CONTEXT_REQUIRED"
BOX_NOT_FOUND = "BOX_NOT_FOUND"
BOX_ACCESS_DENIED = "BOX_ACCESS_DENIED"
BOX_ID_CONFLICT = "BOX_ID_CONFLICT"

# --- object reads ------------------------------------------------------------

CROSS_BOX_REFERENCE = "CROSS_BOX_REFERENCE"

# --- index integrity ---------------------------------------------------------

INDEX_BOX_MISMATCH = "INDEX_BOX_MISMATCH"
INDEX_RECORD_UNSCOPED = "INDEX_RECORD_UNSCOPED"
INDEX_SOURCE_MISSING = "INDEX_SOURCE_MISSING"
INDEX_WRITE_DENIED = "INDEX_WRITE_DENIED"

# --- cache / session / agent -------------------------------------------------

SCOPE_MISMATCH = "SCOPE_MISMATCH"
ANSWER_EVIDENCE_OUT_OF_BOX = "ANSWER_EVIDENCE_OUT_OF_BOX"

BOX_DENIED_MESSAGE = "课题盒子不存在，或你没有访问该盒子的权限。本次请求没有执行任何检索。"
CROSS_BOX_REFERENCE_MESSAGE = "该对象不属于当前课题盒子，或不在当前盒子中，请求已拒绝。"
INDEX_RECORD_UNSCOPED_MESSAGE = (
    "索引记录缺少课题盒子归属，已停用，需要重新索引。"
)
INDEX_BOX_MISMATCH_MESSAGE = (
    "索引记录与来源对象的课题归属不一致，该记录已停用，需要重新索引。"
)

_DEFAULT_MESSAGES: dict[str, str] = {
    BOX_CONTEXT_REQUIRED: "请求缺少课题盒子上下文，请先选择一个课题盒子。",
    BOX_NOT_FOUND: BOX_DENIED_MESSAGE,
    BOX_ACCESS_DENIED: BOX_DENIED_MESSAGE,
    BOX_ID_CONFLICT: "请求中的盒子 ID 不一致，请检查路径、请求头和请求体中的课题盒子。",
    CROSS_BOX_REFERENCE: CROSS_BOX_REFERENCE_MESSAGE,
    INDEX_BOX_MISMATCH: INDEX_BOX_MISMATCH_MESSAGE,
    INDEX_RECORD_UNSCOPED: INDEX_RECORD_UNSCOPED_MESSAGE,
    INDEX_SOURCE_MISSING: "索引记录找不到来源对象，已停用，需要重新索引。",
    INDEX_WRITE_DENIED: "写入索引时未提供可验证的所属课题盒子，请求已拒绝。",
    SCOPE_MISMATCH: "缓存、会话或任务的课题盒子范围与当前请求不一致，已拒绝复用。",
    ANSWER_EVIDENCE_OUT_OF_BOX: "回答引用了其他课题盒子的资料，该回答未采用。",
}

# A "needs re-index" answer is not a retry: the stored record has to be rebuilt
# from an object whose box can be verified.
REINDEX_CODES = frozenset(
    {INDEX_BOX_MISMATCH, INDEX_RECORD_UNSCOPED, INDEX_SOURCE_MISSING}
)
_RETRYABLE_CODES = frozenset({INDEX_SOURCE_MISSING, SCOPE_MISMATCH, ANSWER_EVIDENCE_OUT_OF_BOX})


class BoxScopeError(ValueError):
    """Raised when a request or record cannot be served without breaking isolation.

    Every raise site fails closed: the caller gets an `ErrorInfo` and no document,
    snippet, citation or cached answer. It subclasses `ValueError` rather than
    `ParseError` because `labbox.parsing` raises it too and the import between the
    two packages has to stay one-directional.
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
        self.message = message or message_for_code(code)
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

    @property
    def needs_reindex(self) -> bool:
        return self.code in REINDEX_CODES

    def to_dict(self) -> dict[str, Any]:
        return self.error_info.to_dict()


# Name the isolation error is also published under (see `labbox.boxes.errors`).
BoxIsolationError = BoxScopeError


def message_for_code(code: str) -> str:
    return _DEFAULT_MESSAGES.get(code, "课题盒子隔离校验未通过，请求已拒绝。")


def box_context_error(box_id: Any = None, *, field: str = "box_id") -> BoxScopeError:
    raw = box_id.strip() if isinstance(box_id, str) else box_id
    return BoxScopeError(
        BOX_CONTEXT_REQUIRED,
        details={"field": field, "received": None if raw in (None, "") else str(raw)[:80]},
    )


def access_denied(box_id: str) -> BoxScopeError:
    """One answer for "no such box" and "not your box".

    Reporting them separately would let a caller walk a list of ids and learn
    which boxes exist.
    """

    return BoxScopeError(BOX_ACCESS_DENIED, details={"box_id": _echo(box_id)})


# Kept so the older call sites in this package read the same way as the code.
box_denied = access_denied


def box_id_conflict(details: dict[str, Any]) -> BoxScopeError:
    return BoxScopeError(BOX_ID_CONFLICT, details={key: _echo(value) for key, value in details.items()})


def cross_box_reference(object_type: str, object_id: Any) -> BoxScopeError:
    """The one refusal every cross-box read path returns.

    `details` names the kind and echoes only the id the caller already had, so
    the response carries nothing about the object's real box, title or content.
    """

    return BoxScopeError(
        CROSS_BOX_REFERENCE,
        details={"object_type": object_type, "object_id": _echo(object_id)},
    )


def index_refused(
    code: str,
    *,
    object_type: str,
    object_id: Any,
    box_id: Any = None,
    hint: str | None = None,
) -> BoxScopeError:
    """A record that cannot be tied to a verifiable box, with its integrity code."""

    details: dict[str, Any] = {
        "object_type": object_type,
        "object_id": _echo(object_id),
        "box_id": _echo(box_id) if box_id is not None else None,
        "needs_reindex": code in REINDEX_CODES,
    }
    if hint:
        details["hint"] = hint
    return BoxScopeError(code, details=details)


def _echo(value: Any) -> str | None:
    """Return at most what the caller supplied, truncated — never stored data."""

    if value is None:
        return None
    return str(value)[:80]
