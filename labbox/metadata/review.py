"""User-side review of paper metadata (task 3.3).

Machine extraction can only ever write `pending` / `needs_review`; `confirmed`
appears once member A's UI has recorded the user's decision. Values the user
corrects are written here too, so a corrected field never stays as the guess.
"""

from __future__ import annotations

from typing import Any

from labbox.parsing.models import Paper, ReviewStatus, utc_now

from .errors import META_REVIEW_INVALID, MetadataError
from .models import FIELD_LABELS, FIELD_TARGETS, METADATA_FIELDS, is_empty_value

_LIST_FIELDS = ("authors", "keywords")


def _validate_value(field_name: str, value: Any) -> Any:
    if value is None:
        return None
    if field_name in _LIST_FIELDS:
        if not isinstance(value, (list, tuple)):
            raise MetadataError(
                META_REVIEW_INVALID,
                message=f"{FIELD_LABELS[field_name]}需要填写列表，每个条目为一段文本。",
                details={"field": field_name},
            )
        items = [str(item).strip() for item in value if str(item).strip()]
        return items
    if field_name == "year":
        try:
            year = int(value)
        except (TypeError, ValueError) as exc:
            raise MetadataError(
                META_REVIEW_INVALID,
                message="发表年份需要填写四位数字，例如 2024。",
                details={"field": field_name},
            ) from exc
        if not 1500 <= year <= 2100:
            raise MetadataError(
                META_REVIEW_INVALID,
                message="发表年份超出合理范围，请核对后重新填写。",
                details={"field": field_name, "year": year},
            )
        return year
    text = str(value).strip()
    return text or None


def apply_review(
    paper: Paper,
    decisions: dict[str, str],
    *,
    values: dict[str, Any] | None = None,
    evidence_ids: dict[str, list[str]] | None = None,
) -> dict[str, str]:
    """Record the user's decision per field; returns the resulting review states.

    Confirming an empty field is refused: an empty field is 补录 not 确认, and the
    UI must not be able to mark a paper "已核对" while it still lacks a title. A
    refused decision leaves the whole batch untouched, so a half-applied review
    never looks checked.
    """

    supplied = values or {}
    staged: list[tuple[str, ReviewStatus, Any, list[str] | None]] = []
    for name, status in decisions.items():
        if name not in METADATA_FIELDS:
            raise MetadataError(
                META_REVIEW_INVALID,
                message="不支持的元信息字段，请刷新页面后重试。",
                details={"field": name},
            )
        try:
            review = ReviewStatus(status)
        except ValueError as exc:
            raise MetadataError(
                META_REVIEW_INVALID,
                message="核对状态只能是 pending、needs_review 或 confirmed。",
                details={"field": name, "review_status": status},
            ) from exc

        value = _validate_value(name, supplied[name]) if name in supplied else getattr(
            paper, FIELD_TARGETS[name], None
        )
        if review is ReviewStatus.CONFIRMED and is_empty_value(value):
            raise MetadataError(
                META_REVIEW_INVALID,
                message=f"{FIELD_LABELS[name]}还没有内容，请先补录再确认。",
                details={"field": name},
            )
        replacement = (
            evidence_ids[name] if evidence_ids and name in evidence_ids else None
        )
        staged.append((name, review, value, replacement))

    result: dict[str, str] = {}
    for name, review, value, replacement in staged:
        if name in supplied:
            setattr(paper, FIELD_TARGETS[name], value)
        if replacement is not None:
            paper.metadata_evidence_ids[name] = [
                str(item) for item in replacement if str(item).strip()
            ]
        paper.metadata_review[name] = review.value
        result[name] = review.value

    if result:
        paper.updated_at = utc_now()
    return result


def confirm_fields(paper: Paper, fields: list[str], *, values: dict[str, Any] | None = None) -> dict[str, str]:
    """Shorthand for the "全部按现状确认" button."""

    return apply_review(
        paper, {name: ReviewStatus.CONFIRMED.value for name in fields}, values=values
    )


def unresolved_fields(paper: Paper) -> list[str]:
    """Fields the UI still has to show as 待核对／缺失。"""

    return [
        name
        for name in METADATA_FIELDS
        if paper.metadata_review.get(name) != ReviewStatus.CONFIRMED.value
    ]
