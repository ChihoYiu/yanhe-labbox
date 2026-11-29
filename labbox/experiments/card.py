"""View-model for one experiment card (contract section 6 -> what the screen shows).

The card is deliberately a *projection* of `ExperimentInfo`: the record stays the
single source of truth, and every row here carries the contract key of the field it
came from (`conditions[1]`, `research_object`, `limitations[0]`) next to the record
id, so "查看依据" resolves one field at a time instead of once for the whole record.

Display rules that come straight from the contract's missing-value section:

* `raw_value` is shown verbatim — original number and original unit, never a
  rounded or converted substitute.
* a field the paper does not report renders as :data:`MISSING_VALUE`, not `0`, not
  an empty string, and not a silently dropped row.
* `review_status` is always shown, so `needs_review` cannot hide behind a value
  that looks finished.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from labbox.extraction.models import (
    ExperimentInfo,
    StructuredValue,
    Variable,
    limitation_key,
    research_object_key,
)
from labbox.parsing.models import ReviewStatus
from labbox.parsing.store import PaperStore

from .provenance import RECORD_KEY, FieldEvidence, FieldNote, collect_notes, resolve_field

MISSING_VALUE = "未报告"
MISSING_SECTION = "论文未报告本节内容"

# Card order and titles, following contract section 6.
SECTIONS: tuple[tuple[str, str], ...] = (
    ("research_object", "研究对象"),
    ("materials", "材料"),
    ("methods", "方法"),
    ("conditions", "条件"),
    ("variables", "变量"),
    ("results", "结果"),
    ("limitations", "局限"),
)

SECTION_TITLES = dict(SECTIONS)

# The conditions the card promises to show. A paper that reports no pH gets no pH row
# (the brief asks for the conditions that actually exist), but the card still says so
# in `warnings`: silence about an unreported parameter would hide the uncertainty.
HEADLINE_CONDITIONS: tuple[tuple[str, str], ...] = (
    ("temperature", "温度"),
    ("contact_time", "时间"),
    ("initial_concentration", "浓度"),
    ("ph", "pH"),
    ("sample_size", "样本量"),
    ("adsorbent_dose", "投加量"),
)

# `StructuredValue.name` -> screen label. Unknown names keep their own spelling:
# inventing a friendlier label for a field we do not know would dress up the data.
# The names here are the canonical ones task 3.6's rules emit, plus the aliases this
# package's demo extractor uses.
VALUE_LABELS: dict[str, str] = {
    "temperature": "温度",
    "pyrolysis_temperature": "热解温度",
    "pyrolysis_time": "热解时间",
    "contact_time": "接触时间",
    "time": "时间",
    "duration": "时长",
    "ph": "pH",
    "ph_adjustment": "pH 调节",
    "initial_concentration": "初始浓度",
    "concentration": "浓度",
    "adsorbent_dose": "投加量",
    "dose": "投加量",
    "solution_volume": "溶液体积",
    "sample_size": "样本量",
    "replicates": "重复数",
    "cycle_number": "循环次数",
    "particle_size": "粒径",
    "sieving": "过筛",
    "atmosphere": "气氛",
    "agitation_speed": "转速",
    "shaking_speed": "转速",
    "removal_rate": "去除率",
    "removal_efficiency": "去除率",
    "measurement_error": "测量误差",
    "equilibrium_capacity": "平衡吸附量",
    "max_capacity": "最大吸附容量",
    "rate_constant": "速率常数",
    "kinetic_model": "动力学模型",
    "correlation_coefficient": "拟合优度 R²",
    "coefficient_of_determination": "拟合优度 R²",
    "regeneration_method": "再生方法",
    "model": "模型",
    "adsorbent": "吸附剂",
    "adsorbate": "吸附质",
    "material": "材料",
    "pyrolysis": "热解",
    "grinding_sieving": "研磨过筛",
    "mixing_shaking": "混合振荡",
    "centrifugation": "离心",
    "filtration": "过滤",
    "drying": "干燥",
    "sonication": "超声",
    "calibration": "校准",
    "regeneration": "再生",
    "batch_experiment": "批次实验",
}

ROLE_LABELS = {
    "independent": "自变量",
    "dependent": "因变量",
    "control": "控制变量",
    "other": "其他变量",
}

REVIEW_LABELS = {
    ReviewStatus.PENDING.value: "待核对",
    ReviewStatus.CONFIRMED.value: "已确认",
    ReviewStatus.NEEDS_REVIEW.value: "需复核",
}


def label_for(name: str | None) -> str:
    if not name:
        return MISSING_VALUE
    return VALUE_LABELS.get(name, name.replace("_", " "))


def review_label(status: str | None) -> str:
    return REVIEW_LABELS.get(status or "", str(status or "未知状态"))


def format_value(item: StructuredValue) -> str:
    """Original wording first, normalized value only when there is no raw text."""

    raw = (item.raw_value or "").strip()
    if raw:
        return raw
    if item.normalized_value in (None, ""):
        return MISSING_VALUE
    unit = item.normalized_unit or item.unit or ""
    return f"{item.normalized_value} {unit}".strip()


@dataclass
class CardValue:
    """One rendered row, plus the contract address of the field behind it."""

    field_key: str | None
    section_key: str
    section_title: str
    label: str
    display: str
    is_reported: bool
    experiment_id: str | None = None
    name: str | None = None
    unit: str | None = None
    raw_value: str | None = None
    normalized_value: float | str | None = None
    normalized_unit: str | None = None
    role: str | None = None
    data_type: str | None = None
    review_status: str | None = None
    evidence: FieldEvidence | None = None

    @property
    def review_text(self) -> str:
        """Empty for a row the paper did not report: there is no value to review."""

        if not self.is_reported:
            return ""
        return review_label(self.review_status)

    @property
    def role_text(self) -> str | None:
        return ROLE_LABELS.get(self.role) if self.role else None

    @property
    def note_label(self) -> str:
        """How the reading view names this row when showing who cited the span."""

        if self.label == self.section_title:
            return self.section_title
        return f"{self.section_title}·{self.label}"

    @property
    def value_display(self) -> str:
        """Value with its unit, unless the original wording already carries it."""

        if not self.is_reported:
            return MISSING_VALUE
        if self.unit and self.unit not in self.display:
            return f"{self.display} {self.unit}"
        return self.display

    def to_dict(self) -> dict[str, Any]:
        return {
            "field_key": self.field_key,
            "experiment_id": self.experiment_id,
            "section": self.section_key,
            "section_title": self.section_title,
            "name": self.name,
            "label": self.label,
            "value": self.display,
            "value_display": self.value_display,
            "unit": self.unit,
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "normalized_unit": self.normalized_unit,
            "role": self.role,
            "role_label": self.role_text,
            "data_type": self.data_type,
            "review_status": self.review_status,
            "review_label": self.review_text,
            "is_reported": self.is_reported,
            "evidence": self.evidence.to_dict() if self.evidence else None,
        }


@dataclass
class CardSection:
    key: str
    title: str
    values: list[CardValue] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return all(not item.is_reported for item in self.values)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "values": [item.to_dict() for item in self.values],
            "empty_label": MISSING_SECTION if self.is_empty else None,
        }


@dataclass
class ExperimentCard:
    experiment: ExperimentInfo
    paper_title: str | None
    paper_id: str | None
    box_id: str
    experiment_id: str
    name: str | None
    review_status: str
    sections: list[CardSection]
    record_evidence: FieldEvidence
    warnings: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.name or self.paper_title or "未命名实验记录"

    @property
    def paper_title_label(self) -> str:
        return self.paper_title or "（标题未知论文）"

    @property
    def values(self) -> list[CardValue]:
        return [item for section in self.sections for item in section.values]

    def review_label(self) -> str:
        return review_label(self.review_status)

    def note_entries(self) -> list[tuple[ExperimentInfo, FieldEvidence, str]]:
        """(record, evidence, label) triples that feed the reading-view annotations."""

        return [
            (self.experiment, item.evidence, item.note_label)
            for item in self.values
            if item.evidence is not None and item.evidence.is_citable
        ]

    def notes(self) -> dict[str, list[FieldNote]]:
        return collect_notes(self.note_entries())

    def to_dict(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "box_id": self.box_id,
            "paper_id": self.paper_id,
            "paper_title": self.paper_title,
            "name": self.name,
            "title": self.title,
            "review_status": self.review_status,
            "review_label": self.review_label(),
            "sections": [section.to_dict() for section in self.sections],
            "record_evidence": self.record_evidence.to_dict(),
            "warnings": list(self.warnings),
        }


def build_card(papers: PaperStore, experiment: ExperimentInfo) -> ExperimentCard:
    """Project one record onto card rows and resolve every row's own evidence."""

    paper = (
        papers.paper_in_box(experiment.paper_id, experiment.box_id)
        if experiment.paper_id
        else None
    )
    warnings: list[str] = []
    if experiment.paper_id and paper is None:
        warnings.append("卡片来源论文不在当前盒子中，标题按未知处理。")
    reported = {item.name for item in experiment.conditions}
    unreported = [label for name, label in HEADLINE_CONDITIONS if name not in reported]
    if unreported and reported:
        warnings.append("论文未报告这些常规条件：" + "、".join(unreported))

    return ExperimentCard(
        experiment=experiment,
        paper_title=paper.title if paper else None,
        paper_id=experiment.paper_id,
        box_id=experiment.box_id,
        experiment_id=experiment.id,
        name=experiment.name,
        review_status=experiment.review_status,
        sections=[
            _build_section(papers, experiment, key, title) for key, title in SECTIONS
        ],
        record_evidence=resolve_field(papers, experiment, RECORD_KEY),
        warnings=warnings,
    )


def build_cards(
    papers: PaperStore, experiments: Iterable[ExperimentInfo]
) -> list[ExperimentCard]:
    return [build_card(papers, item) for item in experiments]


def _build_section(
    papers: PaperStore, experiment: ExperimentInfo, key: str, title: str
) -> CardSection:
    if key == "research_object":
        return CardSection(
            key=key,
            title=title,
            values=[
                _text_row(
                    papers,
                    experiment,
                    section_key=key,
                    section_title=title,
                    field_key=research_object_key(),
                    label=title,
                    text=experiment.research_object,
                )
            ],
        )

    if key == "limitations":
        rows = [
            _text_row(
                papers,
                experiment,
                section_key=key,
                section_title=title,
                field_key=limitation_key(index),
                label=f"{title} {index + 1}",
                text=text,
            )
            for index, text in enumerate(experiment.limitations)
        ]
        return CardSection(key=key, title=title, values=rows or [_unreported_row(key, title)])

    rows = [
        _value_row(papers, experiment, section_key=key, section_title=title, index=index, item=item)
        for index, item in enumerate(getattr(experiment, key))
    ]
    return CardSection(key=key, title=title, values=rows or [_unreported_row(key, title)])


def _value_row(
    papers: PaperStore,
    experiment: ExperimentInfo,
    *,
    section_key: str,
    section_title: str,
    index: int,
    item: StructuredValue,
) -> CardValue:
    field_key = f"{section_key}[{index}]"
    display = format_value(item)
    return CardValue(
        field_key=field_key,
        experiment_id=experiment.id,
        section_key=section_key,
        section_title=section_title,
        name=item.name,
        label=label_for(item.name),
        display=display,
        is_reported=display != MISSING_VALUE,
        unit=item.unit,
        raw_value=item.raw_value,
        normalized_value=item.normalized_value,
        normalized_unit=item.normalized_unit,
        role=item.role if isinstance(item, Variable) else None,
        data_type=item.data_type if isinstance(item, Variable) else None,
        review_status=item.review_status,
        evidence=resolve_field(papers, experiment, field_key),
    )


def _text_row(
    papers: PaperStore,
    experiment: ExperimentInfo,
    *,
    section_key: str,
    section_title: str,
    field_key: str,
    label: str,
    text: str | None,
) -> CardValue:
    """A string field: provenance comes from `field_evidence`, not the record."""

    value = (text or "").strip()
    return CardValue(
        field_key=field_key,
        experiment_id=experiment.id,
        section_key=section_key,
        section_title=section_title,
        label=label,
        display=value or MISSING_VALUE,
        is_reported=bool(value),
        review_status=experiment.review_status,
        evidence=resolve_field(papers, experiment, field_key),
    )


def _unreported_row(section_key: str, section_title: str) -> CardValue:
    """Empty bucket: one explicit "未报告" row instead of a vanished section."""

    return CardValue(
        field_key=None,
        section_key=section_key,
        section_title=section_title,
        label=section_title,
        display=MISSING_VALUE,
        is_reported=False,
        evidence=None,
    )
