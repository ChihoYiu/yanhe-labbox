"""The box scope every read and write has to carry (task 4.1).

`resolve_box_context` is the single place a request turns into a box the server is
willing to serve. It fails closed: a missing, malformed or unreachable box raises
instead of widening the query to the whole library.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from .errors import access_denied, box_context_error, cross_box_reference
from .registry import BoxRegistry

MAX_BOX_ID_CHARS = 200
CACHE_KEY_VERSION = "v1"


def normalize_box_id(value: Any) -> str:
    """Trim a caller-supplied box id; anything unusable comes back as `""`."""

    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned or len(cleaned) > MAX_BOX_ID_CHARS:
        return ""
    return cleaned


@dataclass(frozen=True)
class BoxContext:
    """A validated request scope: exactly one box, optionally one user."""

    box_id: str
    user_id: str | None = None
    enforces_access: bool = False

    def owns(self, object_box_id: Any) -> bool:
        return isinstance(object_box_id, str) and object_box_id.strip() == self.box_id

    def require_box(self, object_box_id: Any, *, object_id: str, object_type: str) -> None:
        """Reject ids that do not belong to this box, without saying whether they exist."""

        if not self.owns(object_box_id):
            raise cross_box_reference(object_type, str(object_id))

    def require_same_box(self, other: "BoxContext") -> None:
        if other.box_id != self.box_id:
            raise cross_box_reference("box", "<scope>")

    def cache_key(self, namespace: str, *parts: Any) -> str:
        """A cache key that cannot collide across boxes.

        `box_id` goes in literally (so an operator can see the scope) and inside
        the digest (so two boxes never share an entry, even with the same query).
        """

        payload = "\x1f".join([CACHE_KEY_VERSION, namespace, self.box_id, *(_stable(part) for part in parts)])
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return f"{CACHE_KEY_VERSION}:{namespace}:{self.box_id}:{digest[:32]}"

    def memory_scope(self, session_id: str) -> str:
        """Conversation memory is keyed per box, so a new box never sees old turns."""

        cleaned = (session_id or "").strip() or "default"
        return f"{self.box_id}\x1f{cleaned}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "user_id": self.user_id,
            "enforces_access": self.enforces_access,
        }


def resolve_box_context(
    box_id: Any,
    *,
    user_id: Any = None,
    registry: BoxRegistry | None = None,
) -> BoxContext:
    """Validate a requested box, and the caller's access to it, before any query.

    `registry` is optional because the project has no auth layer yet: with a
    registry the box must exist and the user must be a member; without one the
    box id still has to be present and well-formed. Nothing here falls back to a
    global search.
    """

    cleaned = normalize_box_id(box_id)
    if not cleaned:
        raise box_context_error(box_id)

    actor = (user_id.strip() if isinstance(user_id, str) else "") or ""
    if registry is not None:
        if not actor:
            raise box_context_error(None, field="user_id")
        if not registry.user_can_access(cleaned, actor):
            raise access_denied(cleaned)
        return BoxContext(box_id=cleaned, user_id=actor, enforces_access=True)

    return BoxContext(box_id=cleaned, user_id=actor or None, enforces_access=False)


def _stable(part: Any) -> str:
    if isinstance(part, str):
        return part
    try:
        return json.dumps(part, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return repr(part)
