"""The box check a retrieval request has to pass before any document is read.

Task 4.1 owns this boundary: `labbox.boxscope.context.resolve_box_context` turns a
request into a validated `BoxContext`, and `labbox.boxscope.registry` is the
minimal in-memory registry (boxes plus user membership). Nothing here
re-implements them — this module fixes the one protocol retrieval codes against,
so a real ACL store can replace the in-memory registry without touching the
engine, and it re-exports 4.1's codes and messages so retrieval never invents a
second vocabulary or rewords an isolation answer.

Isolation behaviour relied on:

* a missing or malformed `box_id` fails before recall (`BOX_CONTEXT_REQUIRED`);
* an unknown box *or* a non-member fails with `BOX_ACCESS_DENIED`, one code and
  one message, so a caller cannot probe which boxes exist;
* `BoxContext.require_box()` is the per-record check used at recall time and again
  before a result is returned, and it refuses without saying whether the object
  exists in some other box.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from labbox.boxscope import errors as scope_errors
from labbox.boxscope.context import BoxContext, normalize_box_id, resolve_box_context
from labbox.boxscope.errors import (
    BOX_ACCESS_DENIED,
    BOX_CONTEXT_REQUIRED,
    BoxScopeError,
    message_for_code,
)
from labbox.boxscope.registry import BoxMember, BoxRegistry

from .errors import message_for_code as retrieval_message

__all__ = [
    "BOX_ACCESS_DENIED",
    "BOX_CONTEXT_REQUIRED",
    "BoxAccessPolicy",
    "BoxContext",
    "BoxMember",
    "BoxRegistry",
    "BoxScopeError",
    "CROSS_BOX_REFERENCE",
    "INDEX_BOX_MISMATCH",
    "INDEX_RECORD_UNSCOPED",
    "INDEX_SOURCE_MISSING",
    "describe_code",
    "normalize_box_id",
    "open_box",
]

# Codes task 4.1 owns. Retrieval reports them by name and copies its wording from
# `message_for_code`, so a re-worded isolation answer reaches this module for free.
CROSS_BOX_REFERENCE = scope_errors.CROSS_BOX_REFERENCE
INDEX_BOX_MISMATCH = scope_errors.INDEX_BOX_MISMATCH
INDEX_RECORD_UNSCOPED = scope_errors.INDEX_RECORD_UNSCOPED
INDEX_SOURCE_MISSING = scope_errors.INDEX_SOURCE_MISSING


def describe_code(code: str) -> str:
    """The user-facing Chinese for a code, from task 4.1 or from retrieval itself."""

    text = retrieval_message(code)
    if text is not None:
        return text
    return message_for_code(code)


@runtime_checkable
class BoxAccessPolicy(Protocol):
    """The only registry capability retrieval needs.

    `labbox.boxscope.registry.BoxRegistry` satisfies it structurally; so does a
    database-backed replacement, a per-request permission object, or a test stub.
    Retrieval never asks the policy for box contents — only for access.
    """

    def user_can_access(self, box_id: str, user_id: str | None) -> bool: ...


def open_box(
    box_id: object,
    *,
    user_id: object = None,
    registry: BoxAccessPolicy | None = None,
) -> BoxContext:
    """Resolve the request scope, or raise `BoxScopeError`.

    Without a `registry` the project has no auth layer wired in yet, so the box id
    still has to be present and well-formed and every record is checked against it
    downstream. That is the same behaviour task 4.1 documents, and
    `BoxContext.enforces_access` tells member A which of the two modes ran.
    """

    return resolve_box_context(box_id, user_id=user_id, registry=registry)
