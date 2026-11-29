"""Contract objects for experiment extraction (task 3.6).

Field names, enum values and the null / ``[]`` conventions mirror
docs/数据结构与接口字段约定.md section 6 so member A can render an
`ExperimentInfo` card without a translation layer. The only addition is the
optional `field_evidence` map, which gives per-entry provenance to the two
contract fields that are plain strings (`research_object`, `limitations`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from ..parsing.models import (
    SCHEMA_VERSION,
    ErrorInfo,
    ProcessingStatus,
    ReviewStatus,
    new_id,
    utc_now,
)

# Categories that hold StructuredValue / Variable entries, in contract order.
VALUE_CATEGORIES = ("materials", "methods", "variables", "conditions", "results")

VARIABLE_ROLES = ("independent", "dependent", "control", "other")
VARIABLE_DATA_TYPES = ("number", "category", "datetime", "text")


@dataclass
class StructuredValue:
    """Contract section 6.1: one named fact, quoted as the paper wrote it."""

    name: str
    raw_value: str | None = None
    normalized_value: float | int | str | None = None
    normalized_unit: str | None = None
    unit: str | None = None
    evidence_ids: list[str] = field(default_factory=list)
    review_status: str = ReviewStatus.PENDING.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "normalized_unit": self.normalized_unit,
            "unit": self.unit,
            "evidence_ids": list(self.evidence_ids),
            "review_status": self.review_status,
        }

    @property
    def needs_review(self) -> bool:
        return self.review_status == ReviewStatus.NEEDS_REVIEW.value

    def merge_evidence(self, evidence_id: str) -> None:
        if evidence_id not in self.evidence_ids:
            self.evidence_ids.append(evidence_id)


@dataclass
class Variable(StructuredValue):
    """Contract section 6.1: a `StructuredValue` that also states its role."""

    role: str = "other"
    data_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = super().to_dict()
        payload["role"] = self.role
        payload["data_type"] = self.data_type
        return payload


def research_object_key() -> str:
    return "research_object"


def name_key() -> str:
    return "name"


def limitation_key(index: int) -> str:
    """`field_evidence` key of the i-th entry of `limitations`."""
    return f"limitations[{index}]"


@dataclass
class ExperimentInfo:
    """Contract section 6: one experiment, sample or treatment group."""

    id: str
    box_id: str
    paper_id: str | None = None
    schema_version: str = SCHEMA_VERSION
    name: str | None = None
    research_object: str | None = None
    materials: list[StructuredValue] = field(default_factory=list)
    methods: list[StructuredValue] = field(default_factory=list)
    variables: list[Variable] = field(default_factory=list)
    conditions: list[StructuredValue] = field(default_factory=list)
    results: list[StructuredValue] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    field_evidence: dict[str, list[str]] = field(default_factory=dict)
    review_status: str = ReviewStatus.PENDING.value
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "paper_id": self.paper_id,
            "name": self.name,
            "research_object": self.research_object,
            "materials": [item.to_dict() for item in self.materials],
            "methods": [item.to_dict() for item in self.methods],
            "variables": [item.to_dict() for item in self.variables],
            "conditions": [item.to_dict() for item in self.conditions],
            "results": [item.to_dict() for item in self.results],
            "limitations": list(self.limitations),
            "evidence_ids": list(self.evidence_ids),
            "field_evidence": {
                key: list(value) for key, value in self.field_evidence.items()
            },
            "review_status": self.review_status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def entries(self) -> list[StructuredValue]:
        """Every `StructuredValue` / `Variable` of the record, in field order."""
        out: list[StructuredValue] = []
        for category in VALUE_CATEGORIES:
            out.extend(getattr(self, category))
        return out

    def set_field_evidence(self, key: str, evidence_ids: Iterable[str]) -> None:
        merged = self.field_evidence.setdefault(key, [])
        for evidence_id in evidence_ids:
            if evidence_id not in merged:
                merged.append(evidence_id)
        if not merged:
            self.field_evidence.pop(key, None)

    def refresh_evidence_ids(self) -> list[str]:
        """`evidence_ids` = union of every entry-level and field-level source."""

        collected: list[str] = []
        for entry in self.entries():
            for evidence_id in entry.evidence_ids:
                if evidence_id not in collected:
                    collected.append(evidence_id)
        for ids in self.field_evidence.values():
            for evidence_id in ids:
                if evidence_id not in collected:
                    collected.append(evidence_id)
        self.evidence_ids = collected
        return collected

    @property
    def needs_review(self) -> bool:
        return self.review_status == ReviewStatus.NEEDS_REVIEW.value

    def is_empty(self) -> bool:
        return not (
            self.research_object
            or self.entries()
            or self.limitations
        )

    def missing_categories(self) -> list[str]:
        """Contract fields with no entry at all, for `warnings` text."""
        labels = {
            "materials": "材料",
            "methods": "方法",
            "variables": "变量",
            "conditions": "实验参数与条件",
            "results": "实验结果",
        }
        out = [
            labels[category]
            for category in VALUE_CATEGORIES
            if not getattr(self, category)
        ]
        if not self.limitations:
            out.append("论文陈述的局限")
        if not self.research_object:
            out.insert(0, "研究对象")
        return out


@dataclass
class ExtractionResult:
    """Outcome of one extraction run over one paper.

    On failure `records` stays empty and `error` is set: a failure must never be
    delivered as a list of zero records under a success status.
    """

    status: ProcessingStatus
    box_id: str | None = None
    paper_id: str | None = None
    records: list[ExperimentInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: ErrorInfo | None = None

    @property
    def failed(self) -> bool:
        return self.status is ProcessingStatus.FAILED

    def to_payload(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "paper_id": self.paper_id,
            "experiments": [record.to_dict() for record in self.records],
        }

    def export(self) -> dict[str, Any]:
        """Persistable document: the section 10 envelope plus the record bundle.

        Same `data` shape as `async_response`, so a saved extraction can be
        reloaded and audited without a translation step.
        """

        return {
            "schema_version": SCHEMA_VERSION,
            "processing_status": self.status.value,
            "data": self.to_payload(),
            "warnings": list(self.warnings),
            "error": self.error.to_dict() if self.error else None,
        }


def value_from_dict(raw: dict[str, Any]) -> StructuredValue:
    known = {
        key: value
        for key, value in raw.items()
        if key in StructuredValue.__dataclass_fields__
    }
    if "role" in raw:
        return Variable(**known, role=raw["role"], data_type=raw.get("data_type"))
    return StructuredValue(**known)


def experiment_from_dict(raw: dict[str, Any]) -> ExperimentInfo:
    lists = {
        category: [value_from_dict(item) for item in raw.get(category, [])]
        for category in VALUE_CATEGORIES
    }
    return ExperimentInfo(
        id=raw.get("id") or new_id(),
        box_id=raw["box_id"],
        paper_id=raw.get("paper_id"),
        schema_version=raw.get("schema_version", SCHEMA_VERSION),
        name=raw.get("name"),
        research_object=raw.get("research_object"),
        materials=lists["materials"],
        methods=lists["methods"],
        variables=lists["variables"],  # type: ignore[arg-type]
        conditions=lists["conditions"],
        results=lists["results"],
        limitations=list(raw.get("limitations", [])),
        evidence_ids=list(raw.get("evidence_ids", [])),
        field_evidence={
            key: list(value) for key, value in raw.get("field_evidence", {}).items()
        },
        review_status=raw.get("review_status", ReviewStatus.PENDING.value),
        created_at=raw.get("created_at", utc_now()),
        updated_at=raw.get("updated_at", utc_now()),
    )
