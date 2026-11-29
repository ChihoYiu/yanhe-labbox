"""Provenance audit for extracted experiment records (task 3.6).

`audit_provenance` re-checks, from the stored objects alone, the promise the
extractor makes by construction:

* every non-empty `raw_value`, `research_object` and `limitations` entry is a
  verbatim substring of a cited `EvidenceSpan` of the *same* paper and box;
* every structured entry cites the spans it was read from;
* `normalized_value` / `normalized_unit` only appear where the paper stated one
  unambiguous number with a unit the table can name;
* `ExperimentInfo.evidence_ids` is the union of the entry-level citations.

The UI can run this before saving a card, and the tests run it on every sample,
so "traceable to the paper" is a checked property rather than a claim.
"""

from __future__ import annotations

import re
from typing import Sequence

from ..parsing.models import EvidenceSpan, ProcessingStatus, ReviewStatus
from .models import VALUE_CATEGORIES, ExperimentInfo, StructuredValue, Variable, name_key
from .values import KIND_EXACT, normalize_space, parse_quantity

_ROLE_VALUES = ("independent", "dependent", "control", "other")
_DATA_TYPES = ("number", "category", "datetime", "text")
_REVIEW_VALUES = (ReviewStatus.PENDING.value, ReviewStatus.NEEDS_REVIEW.value, ReviewStatus.CONFIRMED.value)


def audit_provenance(
    records: Sequence[ExperimentInfo],
    spans: Sequence[EvidenceSpan],
) -> list[str]:
    """Return one Chinese sentence per violation; empty means fully traceable."""

    index = {span.id: span for span in spans}
    problems: list[str] = []

    if not records:
        problems.append("没有可审计的实验信息记录。")

    for record in records:
        label = f"记录 {record.id[:8]}"
        problems.extend(_audit_enums(record, label))
        if not record.evidence_ids:
            problems.append(f"{label}的 evidence_ids 为空，界面无法跳转原文。")

        for category in VALUE_CATEGORIES:
            for entry in getattr(record, category):
                problems.extend(_audit_entry(entry, f"{label}·{category}", index))

        problems.extend(_audit_strings(record, index))

        declared = set(record.evidence_ids)
        used: set[str] = set()
        for entry in record.entries():
            used.update(entry.evidence_ids)
        for ids in record.field_evidence.values():
            used.update(ids)
        missing = sorted(used - declared)
        extra = sorted(declared - used)
        if missing:
            problems.append(f"{label}的 evidence_ids 缺少条目引用到的片段：{', '.join(missing)}。")
        if extra:
            problems.append(f"{label}的 evidence_ids 含有条目未使用的片段：{', '.join(extra)}。")
    return problems


def _audit_entry(
    entry: StructuredValue, label: str, index: dict[str, EvidenceSpan]
) -> list[str]:
    problems: list[str] = []
    raw = entry.raw_value

    if raw is None:
        if entry.normalized_value is not None:
            problems.append(f"{label}「{entry.name}」raw_value 为 null 却带 normalized_value。")
        return problems

    if not entry.evidence_ids:
        problems.append(f"{label}「{entry.name}」没有 evidence_ids，无法回到原文。")
        return problems

    cited = [index.get(span_id) for span_id in entry.evidence_ids]
    for span_id, span in zip(entry.evidence_ids, cited):
        if span is None:
            problems.append(f"{label}「{entry.name}」引用了不存在的片段 {span_id[:8]}。")
    texts = [span.text for span in cited if span is not None]
    if not any(_contains(text, raw) for text in texts):
        problems.append(
            f"{label}「{entry.name}」的 raw_value「{raw}」不在所引片段原文中。"
        )

    quantity = parse_quantity(raw)
    if entry.normalized_value is not None:
        if quantity.kind != KIND_EXACT or quantity.number is None:
            problems.append(
                f"{label}「{entry.name}」原文为{quantity.describe()}，不应写 normalized_value。"
            )
        elif entry.normalized_value != quantity.number:
            problems.append(f"{label}「{entry.name}」的 normalized_value 与原文数值不一致。")
        if quantity.normalized_unit and entry.normalized_unit != quantity.normalized_unit:
            problems.append(f"{label}「{entry.name}」的 normalized_unit 与单位表不一致。")
    if entry.normalized_unit is not None and entry.normalized_value is None:
        problems.append(f"{label}「{entry.name}」没有标准化数值，却写了 normalized_unit。")
    if entry.unit is not None and not _contains(raw, entry.unit):
        problems.append(f"{label}「{entry.name}」的 unit「{entry.unit}」不是原文单位。")
    if entry.review_status not in _REVIEW_VALUES:
        problems.append(f"{label}「{entry.name}」的 review_status 非法。")
    # A stated 原文单位 means this entry reports a quantity, so the ambiguity
    # rules apply: an unclear reading must be flagged, never filed as settled.
    if entry.unit and quantity.needs_review and entry.review_status == ReviewStatus.PENDING.value:
        problems.append(
            f"{label}「{entry.name}」原文表达不明确（{quantity.describe()}），须标 needs_review。"
        )
    if isinstance(entry, Variable):
        if entry.role not in _ROLE_VALUES:
            problems.append(f"{label}「{entry.name}」的 role 非法。")
        if entry.data_type is not None and entry.data_type not in _DATA_TYPES:
            problems.append(f"{label}「{entry.name}」的 data_type 非法。")
    return problems


def _audit_strings(
    record: ExperimentInfo, index: dict[str, EvidenceSpan]
) -> list[str]:
    problems: list[str] = []
    label = f"记录 {record.id[:8]}"

    if record.research_object is not None:
        ids = record.field_evidence.get("research_object", [])
        if not ids:
            problems.append(f"{label}的 research_object 缺少 field_evidence['research_object']。")
        elif not any(
            _contains(index[span_id].text, record.research_object)
            for span_id in ids
            if span_id in index
        ):
            problems.append(f"{label}的 research_object「{record.research_object}」不在所引片段原文中。")

    for position, text in enumerate(record.limitations):
        key = f"limitations[{position}]"
        ids = record.field_evidence.get(key, [])
        if not ids:
            problems.append(f"{label}的 {key} 缺少 field_evidence 出处。")
            continue
        if not any(_contains(index[span_id].text, text) for span_id in ids if span_id in index):
            problems.append(f"{label}的 {key}「{_short(text)}」不在所引片段原文中。")

    if record.name is not None:
        ids = record.field_evidence.get(name_key(), [])
        for part in _name_parts(record.name):
            if not any(_contains(index[span_id].text, part) for span_id in ids if span_id in index):
                problems.append(f"{label}的名称片段「{part}」不在所引片段原文中。")

    if record.review_status not in _REVIEW_VALUES:
        problems.append(f"{label}的 review_status 非法。")
    return problems


def _audit_enums(record: ExperimentInfo, label: str) -> list[str]:
    problems: list[str] = []
    if record.schema_version != "1.0":
        problems.append(f"{label}的 schema_version 不是 1.0。")
    if not record.box_id:
        problems.append(f"{label}缺少 box_id。")
    if record.paper_id is None:
        problems.append(f"{label}缺少 paper_id：自动提取的记录必须能回到论文。")
    return problems


def _contains(text: str, needle: str) -> bool:
    return normalize_space(needle).lower() in normalize_space(text).lower()


def _name_parts(name: str) -> list[str]:
    return [part for part in re.split(r"[（）()·/]+", name) if part.strip()]


def _short(text: str, limit: int = 40) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def status_is_consistent(status: str, warnings: Sequence[str], records: Sequence[ExperimentInfo]) -> bool:
    """`partial` must explain itself and `completed` must not carry warnings."""

    if status == ProcessingStatus.COMPLETED.value:
        return bool(records) and not warnings
    if status == ProcessingStatus.PARTIAL.value:
        return bool(records) and bool(warnings)
    if status == ProcessingStatus.FAILED.value:
        return not records
    return True
