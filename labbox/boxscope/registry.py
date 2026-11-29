"""Which boxes exist and who may open them (task 4.1).

In-memory, like `PaperStore`: the project has no database yet, so the registry is
the isolation boundary the retrieval layer can already rely on and that a real
store can replace one-for-one (`export`/`load` keep the same JSON shape).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from labbox.parsing.models import new_id, utc_now

from .errors import access_denied
from .models import ProjectBox

ROLES = ("owner", "member", "viewer")
ACCESS_ROLES = frozenset(ROLES)


@dataclass
class BoxMember:
    box_id: str
    user_id: str
    role: str = "member"
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "user_id": self.user_id,
            "role": self.role,
            "created_at": self.created_at,
        }


class BoxRegistry:
    """Boxes plus user -> box membership."""

    def __init__(
        self,
        boxes: Iterable[ProjectBox] = (),
        members: Iterable[BoxMember] = (),
    ) -> None:
        self._boxes: dict[str, ProjectBox] = {box.id: box for box in boxes}
        self._members: dict[str, dict[str, BoxMember]] = {}
        for member in members:
            self._members.setdefault(member.box_id, {})[member.user_id] = member

    # --- write side ----------------------------------------------------------

    def create(
        self,
        *,
        name: str,
        owner_user_id: str,
        description: str | None = None,
        box_id: str | None = None,
    ) -> ProjectBox:
        """Register a box. `box_id` lets a demo or test use a stable id; a real
        request leaves it out and gets a fresh uuid."""

        cleaned = (name or "").strip()
        if not cleaned:
            raise ValueError("盒子名称不能为空")
        if not (owner_user_id or "").strip():
            raise ValueError("创建盒子需要 owner_user_id")
        wanted = box_id.strip() if isinstance(box_id, str) else ""
        if box_id is not None and not wanted:
            raise ValueError("box_id 不是可用的盒子 ID")
        if wanted and wanted in self._boxes:
            raise ValueError(f"盒子 ID 已存在：{wanted}")
        box = ProjectBox(
            id=wanted or new_id(), name=cleaned, description=description
        )
        self._boxes[box.id] = box
        self._members[box.id] = {
            owner_user_id.strip(): BoxMember(box_id=box.id, user_id=owner_user_id.strip(), role="owner")
        }
        return box

    def add_member(self, box_id: str, user_id: str, *, role: str = "member") -> BoxMember:
        self.require(box_id)
        if role not in ACCESS_ROLES:
            raise ValueError(f"未知的盒子成员角色：{role}")
        cleaned = (user_id or "").strip()
        if not cleaned:
            raise ValueError("成员 user_id 不能为空")
        member = BoxMember(box_id=box_id, user_id=cleaned, role=role)
        self._members.setdefault(box_id, {})[cleaned] = member
        return member

    def touch(self, box_id: str) -> None:
        box = self._boxes.get(box_id)
        if box is not None:
            box.touch()

    # --- read side -----------------------------------------------------------

    def get(self, box_id: str) -> ProjectBox | None:
        return self._boxes.get(box_id)

    def require(self, box_id: str) -> ProjectBox:
        """`access_denied` for a missing box: callers must not learn whether it exists."""

        box = self._boxes.get(box_id)
        if box is None:
            raise access_denied(box_id)
        return box

    def members(self, box_id: str) -> list[BoxMember]:
        return list(self._members.get(box_id, {}).values())

    def user_can_access(self, box_id: str, user_id: str | None) -> bool:
        if not box_id or not user_id:
            return False
        return user_id in self._members.get(box_id, {})

    def boxes_for_user(self, user_id: str) -> list[ProjectBox]:
        return [
            self._boxes[box_id]
            for box_id, users in self._members.items()
            if user_id in users and box_id in self._boxes
        ]

    def __len__(self) -> int:
        return len(self._boxes)

    def delete(self, box_id: str) -> bool:
        self._members.pop(box_id, None)
        return self._boxes.pop(box_id, None) is not None

    # --- persistence ---------------------------------------------------------

    def export(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "boxes": [box.to_dict() for box in self._boxes.values()],
            "members": [
                member.to_dict() for users in self._members.values() for member in users.values()
            ],
        }

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "BoxRegistry":
        boxes = [
            ProjectBox(
                id=raw["id"],
                name=raw.get("name", ""),
                schema_version=raw.get("schema_version", "1.0"),
                description=raw.get("description"),
                created_at=raw.get("created_at", utc_now()),
                updated_at=raw.get("updated_at", utc_now()),
            )
            for raw in payload.get("boxes", [])
            if raw.get("id")
        ]
        members = [
            BoxMember(
                box_id=raw["box_id"],
                user_id=raw["user_id"],
                role=raw.get("role", "member"),
                created_at=raw.get("created_at", utc_now()),
            )
            for raw in payload.get("members", [])
            if raw.get("box_id") and raw.get("user_id")
        ]
        return cls(boxes, members)
