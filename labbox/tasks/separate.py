"""Task 5.7 — 不可比时分开分析 (separate_analysis).

The task is not "make the numbers comparable"; it is to stop merging when the box's
sources differ, and still give every usable source its own result:

* each dataset, experiment group and paper card becomes its own
  :class:`SeparateGroup` with its own source ids, conditions, sample size,
  statistics, charts, provenance and fit state;
* observed differences are written as :class:`SeparationReason` rows with the actual
  value on each side, an impact and the evidence that supports a paper fact;
* :class:`RequiredInformation` lists what would be needed before a future merge or
  fit, so "not comparable" is actionable rather than a dead end;
* a group is never fitted here. When a group has raw x/y observations and a model,
  task 5.5's preflight is rebuilt for that group; its fingerprint, blocking reasons
  and confirmations are returned as a hand-off. Only an explicit 5.5 confirmation
  can execute a fit, and even then only for that one group.

Charts are per group. A :class:`~labbox.tasks.analysis.ChartSpec` created here has
exactly one group in ``series`` and carries the dataset/paper id, variable names,
units, observation count and source range, so the UI cannot accidentally draw a
"merged" curve.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.boxscope.context import BoxContext
from labbox.boxscope.errors import CROSS_BOX_REFERENCE
from labbox.extraction.extractor import extract_from_store
from labbox.extraction.models import ExperimentInfo
from labbox.parsing.models import ProcessingStatus, new_id

from .analysis import (
    METHOD_LABELS,
    SEPARATE_ANALYSIS,
    AnalysisResult,
    AnalysisStore,
    ChartSpec,
    VariableMapping,
    _mapping_objects,
)
from .comparability import (
    CONDITION_QUANTITIES,
    _condition_values_from_context,
    _data_methods,
    _entry_numbers,
    _entry_quantity,
    _fmt,
    _normalize_key,
    _normalize_text,
    _paper_conditions,
    _paper_materials_text,
    _paper_sample_size,
    _quantity_from_text,
    _quantity_label,
    _texts_overlap,
    _unit_from_raw,
    _values_text,
)
from .datasets import (
    DatasetStore,
    DatasetTable,
    _is_missing,
    column_options,
    column_unit,
    find_column,
    numeric_column,
    summarize_numbers,
)
from .errors import (
    FIT_GROUP_TOO_SMALL,
    FIT_NO_RAW_OBSERVATIONS,
    FIT_PREFLIGHT_BLOCKED,
    FIT_SOURCE_IS_SUMMARY,
    TASK_ANALYSIS_PRECONDITION_FAILED,
    TASK_COLUMN_NOT_FOUND,
    TASK_DATASET_NOT_IN_BOX,
    TASK_INPUT_REQUIRED,
    TASK_NO_EVIDENCE,
    TASK_VARIABLE_MAPPING_INCOMPLETE,
    TaskError,
)
from .evidence import EvidenceBroker
from .models import NeedsInput, TaskRequest, TaskResult
from .statistics import MIN_POINTS_FOR_FIT
from .units import ConversionRule, conversion_rule, normalize_unit, same_unit

UNGROUPED = "__ungrouped__"
MAX_CONDITION_GROUPS = 40
MAX_REPORTED_CHART_VALUES = 50

SEPARATION_STATUSES = (
    "mismatch",
    "conversion_required",
    "unknown",
    "reported_summary",
    "different_source",
    "separated",
)

SEPARATION_DIMENSIONS = (
    "variable_meaning",
    "unit",
    "experimental_conditions",
    "measurement_method",
    "sample_scope",
    "source",
    "grouping",
    "data_availability",
)

DIMENSION_LABELS = {
    "variable_meaning": "变量含义",
    "unit": "单位",
    "experimental_conditions": "实验条件",
    "measurement_method": "测量方法",
    "sample_scope": "样本范围",
    "source": "数据来源",
    "grouping": "分组依据",
    "data_availability": "数据可用性",
}

STATUS_LABELS = {
    "mismatch": "不匹配",
    "conversion_required": "需按规则换算",
    "unknown": "未知或缺失",
    "reported_summary": "只有汇总值",
    "different_source": "来源不同",
    "separated": "按组分别呈现",
}

# Which form field would supply the missing item. Kept close to the reason wording
# so the UI can bind an input without parsing Chinese.
_FIELD_BY_DIMENSION = {
    "variable_meaning": "variable_mappings",
    "unit": "variable_mappings",
    "experimental_conditions": "data_context",
    "measurement_method": "data_context",
    "sample_scope": "data_context",
    "source": "fit_data",
    "grouping": "fit_options.group_by",
    "data_availability": "fit_data",
}

_FIT_FIELD_BY_CODE = {
    FIT_GROUP_TOO_SMALL: "dataset_ids",
    FIT_NO_RAW_OBSERVATIONS: "fit_data",
    FIT_SOURCE_IS_SUMMARY: "fit_data",
    "FIT_VARIABLE_MISSING": "variable_mappings",
    "FIT_VARIABLE_MEANING_MISMATCH": "variable_mappings",
    "FIT_UNIT_UNKNOWN": "variable_mappings",
    "FIT_UNIT_INCOMPATIBLE": "variable_mappings",
    "FIT_ALIGNMENT_UNKNOWN": "fit_options.align_by",
    "FIT_CONDITION_INCOMPATIBLE": "fit_options.group_by",
    "FIT_METHOD_INCOMPATIBLE": "fit_options.group_by",
    "FIT_GROUPING_REQUIRED": "fit_options.group_by",
    "FIT_MODEL_UNSUPPORTED": "fit_options.model",
    "FIT_CONFIRMATION_REQUIRED": "fit_confirmation",
}


def _stable_id(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha1(
        "|".join(_stable_text(part) for part in parts).encode("utf-8")
    ).hexdigest()[:12]
    return f"{prefix}-{digest}"


def _stable_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


# --- structured rows ---------------------------------------------------------


@dataclass
class SeparateGroup:
    """One independently analysed source: a dataset group or one paper card."""

    group_id: str
    label: str
    source_type: str
    source_ids: list[str] = field(default_factory=list)
    dataset_id: str | None = None
    paper_id: str | None = None
    experiment_info_id: str | None = None
    analysis_basis: str = "raw_observations"
    status: str = "analyzed"
    selection: dict[str, Any] = field(default_factory=dict)
    conditions: list[dict[str, Any]] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    sample_scope: dict[str, Any] = field(default_factory=dict)
    sample_size: int | None = None
    row_count: int | None = None
    valid_count: int | None = None
    variables: dict[str, Any] = field(default_factory=dict)
    statistics: dict[str, Any] = field(default_factory=dict)
    reported_values: list[dict[str, Any]] = field(default_factory=list)
    charts: list[ChartSpec] = field(default_factory=list)
    fit_state: str = "not_applicable"
    fit_blocking_reasons: list[dict[str, Any]] = field(default_factory=list)
    fit_confirmations_required: list[dict[str, Any]] = field(default_factory=list)
    fit_preflight: dict[str, Any] | None = None
    fit_handoff: dict[str, Any] | None = None
    fit_note: str | None = None
    required_information_ids: list[str] = field(default_factory=list)
    method: str = "描述统计"
    limitations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "label": self.label,
            "source_type": self.source_type,
            "source_id": self.source_ids[0] if self.source_ids else None,
            "source_ids": list(self.source_ids),
            "dataset_id": self.dataset_id,
            "paper_id": self.paper_id,
            "experiment_info_id": self.experiment_info_id,
            "analysis_basis": self.analysis_basis,
            "status": self.status,
            "selection": dict(self.selection),
            "conditions": [dict(item) for item in self.conditions],
            "methods": list(self.methods),
            "sample_scope": dict(self.sample_scope),
            "sample_size": self.sample_size,
            "row_count": self.row_count,
            "valid_count": self.valid_count,
            "variables": dict(self.variables),
            "statistics": dict(self.statistics),
            "reported_values": [dict(item) for item in self.reported_values],
            "charts": [chart.to_dict() for chart in self.charts],
            "fit_state": self.fit_state,
            "fit_blocking_reasons": [dict(item) for item in self.fit_blocking_reasons],
            "fit_confirmations_required": [
                dict(item) for item in self.fit_confirmations_required
            ],
            "fit_preflight": dict(self.fit_preflight) if self.fit_preflight else None,
            "fit_handoff": dict(self.fit_handoff) if self.fit_handoff else None,
            "fit_note": self.fit_note,
            "required_information_ids": list(self.required_information_ids),
            "method": self.method,
            "limitations": list(self.limitations),
            "warnings": list(self.warnings),
            "evidence_ids": list(self.evidence_ids),
            "provenance": dict(self.provenance),
        }

    def source_ref(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "source_id": self.source_ids[0] if self.source_ids else None,
            "dataset_id": self.dataset_id,
            "paper_id": self.paper_id,
            "experiment_info_id": self.experiment_info_id,
            "label": self.label,
            "group_id": self.group_id,
        }


@dataclass
class SeparationReason:
    """One observed difference that keeps the groups apart."""

    dimension: str
    item: str
    item_label: str
    status: str
    difference: str
    impact: str
    groups: list[dict[str, Any]]
    blocking: bool = True
    source_refs: list[dict[str, Any]] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    required_information_ids: list[str] = field(default_factory=list)
    reason_id: str = field(default_factory=new_id)

    @property
    def dimension_label(self) -> str:
        return DIMENSION_LABELS.get(self.dimension, self.dimension)

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason_id": self.reason_id,
            "dimension": self.dimension,
            "dimension_label": self.dimension_label,
            "item": self.item,
            "item_label": self.item_label,
            "status": self.status,
            "status_label": self.status_label,
            "blocking": self.blocking,
            "difference": self.difference,
            "impact": self.impact,
            "groups": [dict(item) for item in self.groups],
            "source_refs": [dict(item) for item in self.source_refs],
            "source_ids": list(
                dict.fromkeys(
                    str(item.get("source_id"))
                    for item in self.source_refs
                    if item.get("source_id")
                )
            ),
            "dataset_ids": list(
                dict.fromkeys(
                    str(item.get("dataset_id"))
                    for item in self.source_refs
                    if item.get("dataset_id")
                )
            ),
            "paper_ids": list(
                dict.fromkeys(
                    str(item.get("paper_id"))
                    for item in self.source_refs
                    if item.get("paper_id")
                )
            ),
            "experiment_info_ids": list(
                dict.fromkeys(
                    str(item.get("experiment_info_id"))
                    for item in self.source_refs
                    if item.get("experiment_info_id")
                )
            ),
            "evidence_ids": list(self.evidence_ids),
            "required_information_ids": list(self.required_information_ids),
            "display": {
                "headline": self.difference,
                "detail": self.impact,
            },
        }


@dataclass
class RequiredInformation:
    """What the box would need before a future merge or group fit."""

    field: str
    prompt: str
    reason: str
    dimension: str | None = None
    scope: str = "cross_group"
    group_ids: list[str] = field(default_factory=list)
    source_refs: list[dict[str, Any]] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    blocks: list[str] = field(default_factory=list)
    priority: str = "medium"
    reason_ids: list[str] = field(default_factory=list)
    item_id: str = field(default_factory=new_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "field": self.field,
            "prompt": self.prompt,
            "reason": self.reason,
            "dimension": self.dimension,
            "scope": self.scope,
            "group_ids": list(self.group_ids),
            "source_refs": [dict(item) for item in self.source_refs],
            "source_ids": list(
                dict.fromkeys(
                    str(item.get("source_id"))
                    for item in self.source_refs
                    if item.get("source_id")
                )
            ),
            "evidence_ids": list(self.evidence_ids),
            "blocks": list(self.blocks),
            "priority": self.priority,
            "reason_ids": list(self.reason_ids),
        }


@dataclass
class SeparateOutcome:
    groups: list[SeparateGroup]
    reasons: list[SeparationReason]
    required_information: list[RequiredInformation]
    comparability_status: str
    summary: str
    limitations: list[str]
    warnings: list[str]
    evidence_ids: list[str]


# --- public handler ----------------------------------------------------------


def run_separate_analysis(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    datasets: DatasetStore | None,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
    store: AnalysisStore | None = None,
    persist: bool = True,
) -> TaskResult:
    """Analyse every usable group separately and never merge them.

    Refusals happen before any computation when a requested dataset or paper is not
    in this box, or when the data-side variable mapping cannot identify a value
    column. Paper-only requests are allowed: a paper card's reported values are a
    usable summary group, but are never treated as raw observations for fitting.
    """

    tables: list[DatasetTable] = []
    for dataset_id in request.dataset_ids:
        table = datasets.get(dataset_id, context.box_id) if datasets is not None else None
        if table is None:
            return _refused(
                request,
                context,
                TASK_DATASET_NOT_IN_BOX,
                [
                    NeedsInput(
                        field="dataset_ids",
                        prompt="请求的数据集不在当前课题盒子中，请重新选择。",
                        reason="数据集不属于该盒子或尚未上传",
                        task_type="data_analysis",
                        options=_dataset_options(datasets, context.box_id),
                    )
                ],
                details={"dataset_id": dataset_id, "box_id": context.box_id},
            )
        tables.append(table)

    if not tables and not request.paper_ids and not request.experiment_info_ids:
        return _refused(
            request,
            context,
            TASK_INPUT_REQUIRED,
            [
                NeedsInput(
                    field="dataset_ids",
                    prompt="要分开分析哪些数据或论文？请选择数据集、论文或实验记录。",
                    reason="请求没有指定任何来源",
                    task_type="data_analysis",
                    options=_source_options(datasets, broker, context.box_id),
                )
            ],
        )

    mappings: list[VariableMapping] = []
    if tables:
        mappings, problems = _mapping_objects(request.variable_mappings, tables)
        if not request.variable_mappings:
            problems = [_mapping_prompt(tables)]
        if problems:
            return _refused(
                request,
                context,
                TASK_COLUMN_NOT_FOUND
                if any("找不到列" in item.prompt for item in problems)
                else TASK_VARIABLE_MAPPING_INCOMPLETE,
                problems,
                details={"missing": [item.field for item in problems]},
            )
        if not any(mapping.role in ("y", "value") for mapping in mappings):
            return _refused(
                request,
                context,
                TASK_VARIABLE_MAPPING_INCOMPLETE,
                [
                    NeedsInput(
                        field="variable_mappings.value",
                        prompt="分开分析需要一条数值列作为结果变量，请选择要分别描述或作图的列。",
                        reason="变量映射缺少数值结果列",
                        task_type="data_analysis",
                        options=_column_options(tables, numeric_only=True),
                    )
                ],
                details={"missing": ["variable_mappings.value"]},
            )

    records, failed_papers, paper_warnings, refusal = _resolve_papers(
        request,
        context=context,
        broker=broker,
        experiments=experiments,
        persist=persist,
    )
    if refusal is not None:
        return refusal

    outcome = build_separate_analysis(
        tables=tables,
        mappings=mappings,
        records=records,
        failed_papers=failed_papers,
        request=request,
        context=context,
        broker=broker,
        experiments=experiments,
        analyses=analyses,
        paper_warnings=paper_warnings,
    )
    groups = outcome.groups
    usable = [group for group in groups if group.status == "analyzed"]
    if not groups or not usable:
        return _refused(
            request,
            context,
            TASK_NO_EVIDENCE if request.paper_ids else TASK_ANALYSIS_PRECONDITION_FAILED,
            [
                NeedsInput(
                    field="fit_data",
                    prompt="所请求的来源没有可读取的数值、条件或论文结果，无法生成独立分析；"
                    "请补充数据行、单位或原始观测后重试。",
                    reason="没有任何可用的分组结果",
                    task_type="data_analysis",
                    options=_source_options(datasets, broker, context.box_id),
                )
            ],
            details={
                "box_id": context.box_id,
                "groups": [
                    {"group_id": group.group_id, "status": group.status}
                    for group in groups
                ],
            },
        )

    reasons = outcome.reasons
    required = outcome.required_information
    status = outcome.comparability_status
    warnings = outcome.warnings
    limitations = outcome.limitations
    evidence_ids = outcome.evidence_ids
    for evidence_id in evidence_ids:
        broker.cite_evidence(evidence_id, relevance=0.6)

    summary = outcome.summary
    result = AnalysisResult(
        id=new_id(),
        box_id=context.box_id,
        title=_title(tables, records),
        analysis_type=SEPARATE_ANALYSIS,
        dataset_ids=[table.dataset.id for table in tables],
        paper_ids=_paper_ids(records, failed_papers),
        experiment_info_ids=[record.id for record in records],
        variable_mappings=mappings,
        comparability_status=status,
        method=SEPARATE_ANALYSIS,
        summary=summary,
        metrics=_metrics(groups),
        charts=[chart for group in groups for chart in group.charts],
        limitations=limitations,
        warnings=warnings,
        evidence_ids=evidence_ids,
        analysis_groups=[group.to_dict() for group in groups],
        separation_reasons=[reason.to_dict() for reason in reasons],
        required_information=[item.to_dict() for item in required],
        processing_status=(
            ProcessingStatus.PARTIAL.value
            if warnings or any(group.status != "analyzed" for group in groups)
            else ProcessingStatus.COMPLETED.value
        ),
    )
    if persist and store is not None:
        store.add(result)

    data = {
        "analysis": result.to_dict(),
        "analysis_id": result.id,
        "method": SEPARATE_ANALYSIS,
        "method_label": METHOD_LABELS.get(SEPARATE_ANALYSIS, SEPARATE_ANALYSIS),
        "comparability_status": status,
        "analysis_groups": [group.to_dict() for group in groups],
        "separation_reasons": [reason.to_dict() for reason in reasons],
        "required_information": [item.to_dict() for item in required],
        "merged_estimate": False,
        "cross_group_comparison": False,
        "fit_executed": False,
        "input_checks": {
            "datasets": [table.dataset.name for table in tables],
            "dataset_ids": [table.dataset.id for table in tables],
            "paper_ids": _paper_ids(records, failed_papers),
            "experiment_info_ids": [record.id for record in records],
            "mappings": [mapping.to_dict() for mapping in mappings],
        },
        "computed_by": "labbox.tasks.separate + labbox.tasks.statistics",
    }
    return TaskResult.ok(
        task_type="data_analysis",
        box_id=context.box_id,
        status=PROCESSING_STATUS_FOR_RESULT.get(
            result.processing_status, ProcessingStatus.PARTIAL
        ),
        data=data,
        answer=summary,
        warnings=warnings,
        citations=broker.citations(),
        request_id=request.request_id,
    )


PROCESSING_STATUS_FOR_RESULT = {
    ProcessingStatus.COMPLETED.value: ProcessingStatus.COMPLETED,
    ProcessingStatus.PARTIAL.value: ProcessingStatus.PARTIAL,
    ProcessingStatus.FAILED.value: ProcessingStatus.FAILED,
}


def build_separate_analysis(
    *,
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    records: Sequence[ExperimentInfo] = (),
    failed_papers: Sequence[dict[str, Any]] = (),
    request: TaskRequest,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
    paper_warnings: Sequence[str] = (),
) -> SeparateOutcome:
    """Build the grouped outcome without persisting an ``AnalysisResult``.

    Box-scope and mapping checks belong to :func:`run_separate_analysis`; this
    builder assumes the inputs are already resolved and only performs the grouping,
    per-group statistics/charts and the task 5.5 preflight hand-off.
    """

    groups: list[SeparateGroup] = []
    for table in tables:
        groups.extend(
            _dataset_groups(
                table,
                request=request,
                mappings=mappings,
                context=context,
                broker=broker,
                experiments=experiments,
                analyses=analyses,
            )
        )
    for record in records:
        groups.append(_paper_group(record, request=request, broker=broker))
    for item in failed_papers:
        groups.append(_failed_paper_group(dict(item)))

    reasons = _separation_reasons(groups, conversions=request.unit_conversions)
    required = _required_information(groups, reasons)
    _link_required_information(reasons, groups, required)
    status = _overall_status(groups, reasons)
    warnings = _warnings(tables, groups, paper_warnings)
    limitations = _limitations(groups, reasons)
    evidence_ids = _collect_evidence(groups, broker)
    summary = _summary(groups, reasons, required, status)
    return SeparateOutcome(
        groups=groups,
        reasons=reasons,
        required_information=required,
        comparability_status=status,
        summary=summary,
        limitations=limitations,
        warnings=warnings,
        evidence_ids=evidence_ids,
    )


# --- source resolution -------------------------------------------------------


def _resolve_papers(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any,
    persist: bool,
) -> tuple[list[ExperimentInfo], list[dict[str, Any]], list[str], TaskResult | None]:
    records: list[ExperimentInfo] = []
    failed: list[dict[str, Any]] = []
    warnings: list[str] = []

    if request.experiment_info_ids:
        if experiments is None:
            return [], [], [], _refused(
                request,
                context,
                TASK_INPUT_REQUIRED,
                [
                    NeedsInput(
                        field="experiment_info_ids",
                        prompt="当前没有可用的实验信息存储，无法读取指定记录。",
                        reason="未接入实验信息存储",
                        task_type="data_analysis",
                    )
                ],
            )
        for experiment_id in request.experiment_info_ids:
            record = experiments.get(experiment_id, context.box_id)
            if record is None:
                return [], [], [], _refused(
                    request,
                    context,
                    CROSS_BOX_REFERENCE,
                    [
                        NeedsInput(
                            field="experiment_info_ids",
                            prompt="该实验信息不属于当前课题盒子，请重新选择。",
                            reason="记录不属于该盒子或不存在",
                            task_type="data_analysis",
                        )
                    ],
                    details={"experiment_info_id": experiment_id, "box_id": context.box_id},
                )
            records.append(record)

    known_papers = {record.paper_id for record in records if record.paper_id}
    for paper_id in request.paper_ids:
        if paper_id in known_papers:
            continue
        try:
            paper = broker.require_paper(paper_id)
        except TaskError as exc:
            return [], [], [], _refused(
                request,
                context,
                exc.code,
                [
                    NeedsInput(
                        field="paper_ids",
                        prompt="请求的论文不在当前课题盒子中，请重新选择。",
                        reason="论文不属于该盒子或尚未导入",
                        task_type="data_analysis",
                        options=_paper_options(broker, context.box_id),
                    )
                ],
                details={"paper_id": paper_id, "box_id": context.box_id},
            )
        title = paper.title or paper_id
        stored = (
            list(experiments.list(context.box_id, paper_id=paper_id))
            if experiments is not None
            else []
        )
        usable = [item for item in stored if not item.is_empty()]
        if not stored:
            run = extract_from_store(broker.papers, box_id=context.box_id, paper_id=paper_id)
            if run.failed:
                failed.append(
                    {
                        "paper_id": paper_id,
                        "title": title,
                        "error": run.error.message if run.error else "实验信息提取未完成",
                    }
                )
                warnings.append(f"《{title}》无法读取实验信息，未生成独立分析组。")
                continue
            usable = [item for item in run.records if not item.is_empty()]
            if persist and experiments is not None:
                for card in run.records:
                    experiments.add(card)
        if not usable:
            failed.append(
                {
                    "paper_id": paper_id,
                    "title": title,
                    "error": "没有可用的实验信息记录",
                }
            )
            warnings.append(f"《{title}》没有可用的实验信息记录，未生成独立分析组。")
            continue
        records.extend(usable)
        known_papers.add(paper_id)

    return records, failed, warnings, None


def _paper_ids(
    records: Sequence[ExperimentInfo], failed: Sequence[dict[str, Any]]
) -> list[str]:
    return list(
        dict.fromkeys(
            [
                *(record.paper_id for record in records if record.paper_id),
                *(str(item.get("paper_id")) for item in failed if item.get("paper_id")),
            ]
        )
    )


# --- dataset groups ----------------------------------------------------------


def _dataset_groups(
    table: DatasetTable,
    *,
    request: TaskRequest,
    mappings: Sequence[VariableMapping],
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any,
    analyses: AnalysisStore | None,
) -> list[SeparateGroup]:
    dataset = table.dataset
    y_mapping = next(
        (
            mapping
            for mapping in mappings
            if mapping.dataset_id == dataset.id and mapping.role in ("y", "value")
        ),
        None,
    )
    x_mapping = next(
        (
            mapping
            for mapping in mappings
            if mapping.dataset_id == dataset.id and mapping.role == "x"
        ),
        None,
    )
    group_mapping = next(
        (
            mapping
            for mapping in mappings
            if mapping.dataset_id == dataset.id and mapping.role == "group"
        ),
        None,
    )
    group_column = (
        find_column(dataset, group_mapping.column_name) if group_mapping else None
    )
    if group_column is None:
        group_column = _detect_group_column(dataset, mappings)
    y_column = find_column(dataset, y_mapping.column_name) if y_mapping else None
    x_column = find_column(dataset, x_mapping.column_name) if x_mapping else None
    condition_columns = _condition_columns(dataset, mappings)
    if group_column is not None:
        condition_columns = [
            (quantity, column)
            for quantity, column in condition_columns
            if str(column.get("name")) != str(group_column.get("name"))
        ]
    mapped_columns = {
        (mapping.dataset_id, mapping.column_name) for mapping in mappings
    }

    buckets, selection = _buckets(
        table,
        group_column=group_column,
        condition_columns=condition_columns,
        mapped_columns=mapped_columns,
    )
    data_context = dict(request.data_context or {})
    out: list[SeparateGroup] = []
    for key, label, rows, bucket_selection in buckets:
        subset = DatasetTable(dataset=dataset, rows=list(rows))
        values, notes = numeric_column(subset, y_column) if y_column else ([], [])
        statistics = summarize_numbers(values)
        for stat_name in ("mean", "sd", "min", "max", "median"):
            statistics.setdefault(stat_name, None)
        statistics.update(
            {
                "unit": column_unit(y_column),
                "column": str(y_column.get("name")) if y_column else None,
                "row_count": len(rows),
                "valid_count": len(values),
            }
        )
        conditions = _dataset_condition_entries(
            table,
            rows,
            group_column=group_column,
            group_label=label,
            condition_columns=condition_columns,
            data_context=data_context,
        )
        sample_size_explicit = _dataset_sample_size(
            dataset, rows, data_context=data_context
        )
        sample_size = (
            sample_size_explicit
            if sample_size_explicit is not None
            else (len(values) or None)
        )
        sample_scope = _dataset_sample_scope(data_context)
        methods = _data_methods(data_context)
        points = _paired_points(rows, x_column, y_column)
        charts = _dataset_charts(
            dataset=dataset,
            group_id=_stable_id("group", dataset.id, key),
            group_label=label,
            y_column=y_column,
            x_column=x_column,
            y_mapping=y_mapping,
            x_mapping=x_mapping,
            values=values,
            points=points,
            statistics=statistics,
        )
        fit = _dataset_fit_state(
            table=table,
            rows=rows,
            request=request,
            context=context,
            broker=broker,
            experiments=experiments,
            analyses=analyses,
            x_mapping=x_mapping,
            y_mapping=y_mapping,
            group_label=label,
            group_column=group_column,
            points=points,
        )
        status = "analyzed" if values else "insufficient"
        limitations = [
            f"该组来自数据集「{dataset.name}」的 {len(rows)} 行，"
            f"统计使用列「{str(y_column.get('name')) if y_column else '未映射'}」的 "
            f"{len(values)} 个有效数值"
            + (
                f"（{column_unit(y_column)}，范围 {statistics.get('min')}–{statistics.get('max')}）"
                if values and column_unit(y_column)
                else ""
            )
            + "。",
            "本组统计与图表独立计算，未与其他组拼接为共同统计、共同曲线或跨来源拟合。",
            "并列展示各组结果不代表不同材料或研究条件的优劣。",
        ]
        if y_column is None:
            limitations.append("该数据集没有映射到结果变量列，未计算数值摘要。")
        elif not values:
            limitations.append("该数据集分组内没有可解析的数值，只有行数信息。")
        if y_column is not None and not column_unit(y_column):
            limitations.append("结果列未记录单位，数值含义尚未确认，不能与其他单位合并。")
        if len(values) < 3:
            limitations.append(
                f"该组有效数值为 {len(values)} 个，小于 {MIN_POINTS_FOR_FIT}，不进行趋势或拟合。"
            )
        if not conditions:
            limitations.append("该组没有记录实验条件；未知条件不能视为与其他组相同。")
        if x_mapping and y_mapping and len(points) < MIN_POINTS_FOR_FIT:
            limitations.append(
                f"自变量与因变量的有效配对观测点为 {len(points)} 个，"
                f"少于拟合所需的 {MIN_POINTS_FOR_FIT} 个。"
            )

        out.append(
            SeparateGroup(
                group_id=_stable_id("group", dataset.id, key),
                label=label,
                source_type="dataset",
                source_ids=[dataset.id],
                dataset_id=dataset.id,
                analysis_basis="raw_observations",
                status=status,
                selection=bucket_selection,
                conditions=conditions,
                methods=methods,
                sample_scope=sample_scope,
                sample_size=sample_size,
                row_count=len(rows),
                valid_count=len(values),
                variables=_dataset_variables(x_mapping, y_mapping, group_mapping),
                statistics=statistics,
                charts=charts,
                fit_state=fit["fit_state"],
                fit_blocking_reasons=fit["fit_blocking_reasons"],
                fit_confirmations_required=fit["fit_confirmations_required"],
                fit_preflight=fit["fit_preflight"],
                fit_handoff=fit["fit_handoff"],
                fit_note=fit["fit_note"],
                method=(
                    "描述统计"
                    + (" + 散点图" if x_column is not None and points else "")
                    + (" + 箱线图" if x_column is None and values else "")
                    + "（未执行拟合）"
                ),
                limitations=limitations,
                warnings=list(dict.fromkeys(notes)),
                evidence_ids=[],
                provenance={
                    "dataset_id": dataset.id,
                    "dataset_name": dataset.name,
                    "file_name": dataset.file_name,
                    "data_ref": dataset.data_ref,
                    "row_count": len(rows),
                    "columns": [
                        str(column.get("name"))
                        for column in (x_column, y_column, group_column)
                        if column is not None
                    ],
                    "condition_columns": [
                        str(column.get("name")) for _name, column in condition_columns
                    ],
                    "group_column": str(group_column.get("name"))
                    if group_column is not None
                    else None,
                    "selection": bucket_selection.get("basis"),
                    "sample_size_source": (
                        "reported" if sample_size_explicit is not None else "valid_values"
                    ),
                },
            )
        )
    if not out:
        out.append(_empty_dataset_group(table, selection))
    return out


def _buckets(
    table: DatasetTable,
    *,
    group_column: dict[str, Any] | None,
    condition_columns: Sequence[tuple[str, dict[str, Any]]],
    mapped_columns: set[tuple[str, str]],
) -> tuple[
    list[tuple[str, str, list[dict[str, str]], dict[str, Any]]],
    dict[str, Any],
]:
    if group_column is not None:
        buckets = _bucket_by_group(table, group_column)
        return buckets, {
            "basis": "group_column",
            "group_column": str(group_column.get("name")),
            "criteria": f"按列「{str(group_column.get('name'))}」的取值分组，不跨组拼接行。",
        }

    varying = [
        (name, column)
        for name, column in condition_columns
        if _distinct_values(table.rows, column) > 1
    ]
    if varying:
        buckets = _bucket_by_conditions(table, varying)
        if buckets:
            return buckets, {
                "basis": "condition_columns",
                "condition_columns": [str(column.get("name")) for _name, column in varying],
                "criteria": (
                    "按已知条件列的组合分组："
                    + "、".join(_condition_label(name, column) for name, column in varying)
                    + "；空值单独列为未标注组，不并入其他组。"
                ),
            }
    return (
        [
            (
                "__all__",
                f"数据集：{table.dataset.name}",
                list(table.rows),
                {
                    "basis": "dataset",
                    "criteria": "该数据集没有分组列，也没有可区分组的已知条件；整体列为一个来源组。",
                },
            )
        ],
        {"basis": "dataset", "criteria": "整个数据集作为一个来源组。"},
    )


def _bucket_by_group(
    table: DatasetTable, group_column: dict[str, Any]
) -> list[tuple[str, str, list[dict[str, str]], dict[str, Any]]]:
    column_name = str(group_column.get("name"))
    buckets: dict[str, list[dict[str, str]]] = {}
    order: list[str] = []
    for row in table.rows:
        raw = str(row.get(column_name, "")).strip()
        key = raw or UNGROUPED
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(row)
    out = []
    for key in order:
        raw_label = "未标注组别" if key == UNGROUPED else key
        label = f"{table.dataset.name} · {raw_label}"
        out.append(
            (
                key,
                label,
                buckets[key],
                {
                    "basis": "group_column",
                    "group_column": column_name,
                    "group_value": None if key == UNGROUPED else key,
                    "ungrouped": key == UNGROUPED,
                    "criteria": (
                        f"按列「{column_name}」取值「{raw_label}」筛选行；不与其他组拼接。"
                    ),
                },
            )
        )
    return out


def _bucket_by_conditions(
    table: DatasetTable,
    varying: Sequence[tuple[str, dict[str, Any]]],
) -> list[tuple[str, str, list[dict[str, str]], dict[str, Any]]]:
    columns = [column for _name, column in varying]
    names = [str(column.get("name")) for column in columns]
    buckets: dict[tuple[str, ...], list[dict[str, str]]] = {}
    order: list[tuple[str, ...]] = []
    for row in table.rows:
        key = tuple(str(row.get(name, "")).strip() for name in names)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(row)
    if len(order) > MAX_CONDITION_GROUPS:
        return []
    out = []
    for key in order:
        parts = []
        for (quantity, column), value in zip(varying, key):
            parts.append(
                f"{_condition_label(quantity, column)}={value or '未标注'}"
            )
        label = "；".join(parts) if parts else f"数据集：{table.dataset.name}"
        label = f"{table.dataset.name} · {label}" if parts else label
        out.append(
            (
                "|".join(key),
                label,
                buckets[key],
                {
                    "basis": "condition_columns",
                    "condition_columns": names,
                    "condition_values": {
                        name: value or None for name, value in zip(names, key)
                    },
                    "ungrouped": any(not value for value in key),
                    "criteria": (
                        "按已知条件列「" + "、".join(names) + "」的组合筛选行；"
                        "空值为未标注组，不推断其归属。"
                    ),
                },
            )
        )
    return out


def _condition_columns(
    dataset: Any, mappings: Sequence[VariableMapping]
) -> list[tuple[str, dict[str, Any]]]:
    mapped = {(mapping.dataset_id, mapping.column_name) for mapping in mappings}
    out: list[tuple[str, dict[str, Any]]] = []
    for column in dataset.columns:
        name = str(column.get("name"))
        if (dataset.id, name) in mapped:
            continue
        quantity = (
            _quantity_from_text(str(column.get("display_name") or ""))
            or _quantity_from_text(name)
            or _quantity_from_text(str(column.get("display_name") or name))
        )
        if quantity in ("sample_size", "replicates"):
            continue
        role = str(column.get("role") or "")
        if role == "condition" or quantity in CONDITION_QUANTITIES:
            out.append((quantity or _normalize_key(column.get("display_name") or name), column))
    return out


def _detect_group_column(
    dataset: Any, mappings: Sequence[VariableMapping]
) -> dict[str, Any] | None:
    """Recognise an explicit 组别/group column when the request omitted one.

    A column literally called 组别/分组/处理组 is an experimental-group identifier,
    not a confounding condition. Detecting it does not merge anything; it only
    stops the column being compared as if it were a measured condition.
    """

    mapped = {(mapping.dataset_id, mapping.column_name) for mapping in mappings}
    for column in dataset.columns:
        name = str(column.get("name"))
        if (dataset.id, name) in mapped:
            continue
        if str(column.get("data_type")) not in ("category", "text"):
            continue
        key = _normalize_key(name)
        if key in {
            "组别",
            "分组",
            "组",
            "处理",
            "处理组",
            "实验组",
            "group",
            "groupname",
            "samplegroup",
            "treatment",
            "treatmentgroup",
        } or any(token in name for token in ("组别", "处理组", "实验组")):
            return column
    return None


def _condition_label(quantity: str, column: dict[str, Any]) -> str:
    if quantity in ("", "unknown"):
        return str(column.get("display_name") or column.get("name") or "条件")
    return _quantity_label(quantity)


def _distinct_values(rows: Sequence[dict[str, str]], column: dict[str, Any]) -> int:
    name = str(column.get("name"))
    return len(
        {
            str(row.get(name, "")).strip()
            for row in rows
            if str(row.get(name, "")).strip()
        }
    )


def _dataset_condition_entries(
    table: DatasetTable,
    rows: Sequence[dict[str, str]],
    *,
    group_column: dict[str, Any] | None,
    group_label: str,
    condition_columns: Sequence[tuple[str, dict[str, Any]]],
    data_context: dict[str, Any],
) -> list[dict[str, Any]]:
    dataset = table.dataset
    entries: list[dict[str, Any]] = []
    if group_column is not None:
        entries.append(
            {
                "name": "experiment_group",
                "label": "实验组",
                "raw_value": group_label,
                "value": group_label,
                "values": [group_label],
                "unit": None,
                "status": "reported",
                "source_type": "dataset",
                "source_id": dataset.id,
                "dataset_id": dataset.id,
                "field": str(group_column.get("name")),
                "evidence_ids": [],
            }
        )
    for quantity, column in condition_columns:
        name = str(column.get("name"))
        cells = [str(row.get(name, "")).strip() for row in rows]
        missing_count = sum(1 for cell in cells if _is_missing(cell))
        raw_values = [cell for cell in cells if not _is_missing(cell)]
        unique = list(dict.fromkeys(raw_values))
        numbers, _notes = numeric_column(
            DatasetTable(dataset=dataset, rows=list(rows)), column
        )
        unit = column_unit(column)
        entry = {
            "name": quantity,
            "label": _condition_label(quantity, column),
            "raw_value": unique[0] if len(unique) == 1 else "；".join(unique) or None,
            "value": None,
            "values": numbers if numbers else unique,
            "unit": unit,
            "status": "reported",
            "missing_count": missing_count,
            "source_type": "dataset",
            "source_id": dataset.id,
            "dataset_id": dataset.id,
            "field": name,
            "evidence_ids": [],
        }
        if not unique and not numbers:
            entry.update({"value": None, "status": "not_recorded", "raw_value": None})
        elif missing_count:
            entry["status"] = "unknown"
            entry["value"] = None
        elif len(unique) == 1:
            entry["value"] = numbers[0] if numbers else unique[0]
        else:
            entry["status"] = "mixed"
            entry["value"] = None
        entries.append(entry)

    existing = {str(item.get("name")) for item in entries}
    for raw in data_context.get("conditions") or []:
        if not isinstance(raw, dict):
            continue
        name = _quantity_from_text(str(raw.get("name") or raw.get("field") or ""))
        if not name:
            name = _normalize_key(str(raw.get("name") or ""))
        if not name or name in ("sample_size", "replicates") or name in existing:
            continue
        values = _condition_values_from_context(raw)
        unit = raw.get("unit") or _unit_from_raw(str(raw.get("raw_value") or ""))
        entries.append(
            {
                "name": name,
                "label": _quantity_label(name),
                "raw_value": raw.get("raw_value"),
                "value": raw.get("value")
                if raw.get("value") is not None
                else (values[0] if len(values) == 1 else None),
                "values": values,
                "unit": unit,
                "status": "reported" if values or raw.get("raw_value") else "not_recorded",
                "source_type": "data_context",
                "source_id": dataset.id,
                "dataset_id": dataset.id,
                "field": str(raw.get("source") or raw.get("name") or name),
                "evidence_ids": [],
            }
        )
        existing.add(name)
    return entries


def _dataset_sample_size(
    dataset: Any,
    rows: Sequence[dict[str, str]],
    *,
    data_context: dict[str, Any],
) -> int | None:
    sample = data_context.get("sample") if isinstance(data_context.get("sample"), dict) else {}
    raw_n = sample.get("n")
    if isinstance(raw_n, (int, float)) and raw_n > 0:
        return int(raw_n)
    for column in dataset.columns:
        quantity = (
            _quantity_from_text(str(column.get("display_name") or ""))
            or _quantity_from_text(str(column.get("name") or ""))
        )
        if quantity not in ("sample_size", "replicates"):
            continue
        name = str(column.get("name"))
        for row in rows:
            try:
                value = float(str(row.get(name, "")).replace(" ", "").replace(",", ""))
            except ValueError:
                continue
            if value > 0:
                return int(value)
    return None


def _dataset_sample_scope(data_context: dict[str, Any]) -> dict[str, Any]:
    sample = data_context.get("sample") if isinstance(data_context.get("sample"), dict) else {}
    return {
        "sample_type": sample.get("sample_type"),
        "source": sample.get("source"),
        "pretreatment": sample.get("pretreatment"),
        "n": sample.get("n"),
        "description": "；".join(
            str(value)
            for value in (
                sample.get("sample_type"),
                sample.get("source"),
                sample.get("pretreatment"),
            )
            if value
        )
        or None,
    }


def _dataset_variables(
    x_mapping: VariableMapping | None,
    y_mapping: VariableMapping | None,
    group_mapping: VariableMapping | None,
) -> dict[str, Any]:
    def payload(mapping: VariableMapping | None, role: str) -> dict[str, Any] | None:
        if mapping is None:
            return None
        return {
            "role": role,
            "column_name": mapping.column_name,
            "standard_name": mapping.standard_name,
            "label": mapping.standard_name or mapping.column_name,
            "unit": mapping.dataset_unit,
            "data_type": mapping.data_type,
            "review_status": mapping.review_status,
        }

    return {
        "x": payload(x_mapping, "x"),
        "y": payload(y_mapping, "y"),
        "group": payload(group_mapping, "group"),
    }


def _paired_points(
    rows: Sequence[dict[str, str]],
    x_column: dict[str, Any] | None,
    y_column: dict[str, Any] | None,
) -> list[list[float]]:
    if x_column is None or y_column is None:
        return []
    x_name, y_name = str(x_column.get("name")), str(y_column.get("name"))
    out: list[list[float]] = []
    for row in rows:
        try:
            x = float(str(row.get(x_name, "")).replace(" ", "").replace(",", ""))
            y = float(str(row.get(y_name, "")).replace(" ", "").replace(",", ""))
        except ValueError:
            continue
        out.append([x, y])
    return out


def _dataset_charts(
    *,
    dataset: Any,
    group_id: str,
    group_label: str,
    y_column: dict[str, Any] | None,
    x_column: dict[str, Any] | None,
    y_mapping: VariableMapping | None,
    x_mapping: VariableMapping | None,
    values: Sequence[float],
    points: Sequence[Sequence[float]],
    statistics: dict[str, Any],
) -> list[ChartSpec]:
    if y_column is None:
        return []
    y_label = (
        y_mapping.standard_name
        if y_mapping and y_mapping.standard_name
        else str(y_column.get("display_name") or y_column.get("name"))
    )
    y_unit = column_unit(y_column)
    x_label = (
        x_mapping.standard_name
        if x_mapping and x_mapping.standard_name
        else str(x_column.get("display_name") or x_column.get("name"))
        if x_column is not None
        else None
    )
    x_unit = column_unit(x_column)
    source = group_label
    if x_column is not None and len(points) >= 2:
        x_values = [point[0] for point in points]
        y_values = [point[1] for point in points]
        return [
            ChartSpec(
                chart_type="scatter",
                title=f"{group_label}：{y_label} – {x_label}（仅本组，未拟合）",
                x_axis={
                    "name": x_label,
                    "unit": x_unit,
                    "column": str(x_column.get("name")),
                    "range": [min(x_values), max(x_values)],
                },
                y_axis={
                    "name": y_label,
                    "unit": y_unit,
                    "column": str(y_column.get("name")),
                    "range": [min(y_values), max(y_values)],
                },
                series=[
                    {
                        "label": source,
                        "source_type": "dataset",
                        "dataset_id": dataset.id,
                        "dataset_name": dataset.name,
                        "group_id": group_id,
                        "group": group_label,
                        "points": [list(point) for point in points],
                        "n": len(points),
                        "unit": y_unit,
                        "x_column": str(x_column.get("name")),
                        "y_column": str(y_column.get("name")),
                        "x_range": [min(x_values), max(x_values)],
                        "y_range": [min(y_values), max(y_values)],
                        "observation_type": "raw_observations",
                    }
                ],
                unit=y_unit,
                data_ref=dataset.data_ref or f"dataset:{dataset.id}",
                description=(
                    f"仅本组 {group_label} 的原始观测散点（n={len(points)}），未拟合；"
                    "不与其他组或论文报告值合并。"
                ),
                data_range={
                    "x": [min(x_values), max(x_values)],
                    "y": [min(y_values), max(y_values)],
                    "x_unit": x_unit,
                    "y_unit": y_unit,
                },
                filters=[
                    {
                        "kind": "scope",
                        "dataset_ids": [dataset.id],
                        "group": group_label,
                        "group_id": group_id,
                        "rows": "本组全部数据行",
                    },
                    {
                        "kind": "paired_observations",
                        "policy": "只绘制本组 x/y 同时可解析的观测点；缺失或非数值不插补。",
                    },
                ],
                missing_handling={
                    "policy": "缺失或非数值的单元格不插补，也不以 0 代替；仅绘制可配对点。",
                    "group": group_label,
                },
                point_count=len(points),
                sources=[
                    {
                        "source_type": "dataset",
                        "source_id": dataset.id,
                        "dataset_id": dataset.id,
                        "label": dataset.name,
                        "data_ref": dataset.data_ref,
                        "columns": [str(x_column.get("name")), str(y_column.get("name"))],
                        "group": group_label,
                    }
                ],
                notes=[
                    "本组独立作图；组间条件或单位差异见 analysis_groups 的 separation 说明。",
                ],
            )
        ]
    if len(values) < 2:
        return []
    return [
        ChartSpec(
            chart_type="boxplot",
            title=f"{group_label}：{y_label}（仅本组）",
            x_axis={"name": "实验组", "unit": None},
            y_axis={
                "name": y_label,
                "unit": y_unit,
                "column": str(y_column.get("name")),
                "range": [min(values), max(values)],
            },
            series=[
                {
                    "label": source,
                    "source_type": "dataset",
                    "dataset_id": dataset.id,
                    "dataset_name": dataset.name,
                    "group_id": group_id,
                    "group": group_label,
                    "values": list(values),
                    "n": len(values),
                    "mean": statistics.get("mean"),
                    "sd": statistics.get("sd"),
                    "unit": y_unit,
                    "value_range": [min(values), max(values)],
                    "observation_type": "raw_observations",
                }
            ],
            unit=y_unit,
            data_ref=dataset.data_ref or f"dataset:{dataset.id}",
            description=(
                f"仅本组 {group_label} 的 {y_label} 原始观测分布（n={len(values)}）；"
                "不与其他组或论文报告值合并。"
            ),
            data_range={
                "x": [group_label],
                "y": [min(values), max(values)],
                "y_unit": y_unit,
            },
            filters=[
                {
                    "kind": "scope",
                    "dataset_ids": [dataset.id],
                    "group": group_label,
                    "group_id": group_id,
                    "rows": "本组全部数据行",
                },
                {
                    "kind": "single_column",
                    "policy": "只使用本组可解析的数值；缺失或非数值不插补。",
                },
            ],
            missing_handling={
                "policy": "缺失或非数值的单元格不插补，也不以 0 代替。",
                "group": group_label,
            },
            point_count=len(values),
            sources=[
                {
                    "source_type": "dataset",
                    "source_id": dataset.id,
                    "dataset_id": dataset.id,
                    "label": dataset.name,
                    "data_ref": dataset.data_ref,
                    "columns": [str(y_column.get("name"))],
                    "group": group_label,
                }
            ],
            notes=[
                "本组独立作图；组间条件或单位差异见 analysis_groups 的 separation 说明。",
            ],
        )
    ]


def _dataset_fit_state(
    *,
    table: DatasetTable,
    rows: Sequence[dict[str, str]],
    request: TaskRequest,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any,
    analyses: AnalysisStore | None,
    x_mapping: VariableMapping | None,
    y_mapping: VariableMapping | None,
    group_label: str,
    group_column: dict[str, Any] | None,
    points: Sequence[Sequence[float]],
) -> dict[str, Any]:
    handoff = {
        "method": "curve_fit",
        "dataset_ids": [table.dataset.id],
        "variable_mappings": [
            mapping.to_dict() for mapping in (x_mapping, y_mapping) if mapping
        ],
        "group_by": str(group_column.get("name")) if group_column is not None else None,
        "group_label": group_label,
        "note": (
            "拟合同一组数据时仍需在任务 5.5 的预检查中逐项确认；"
            "本次分开分析没有调用拟合代码。"
        ),
    }
    if x_mapping is None or y_mapping is None:
        return {
            "fit_state": "not_applicable",
            "fit_blocking_reasons": [],
            "fit_confirmations_required": [],
            "fit_preflight": None,
            "fit_handoff": handoff,
            "fit_note": "该组没有同时映射自变量和因变量，本次不评估拟合。",
        }
    if len(points) < MIN_POINTS_FOR_FIT:
        return {
            "fit_state": "blocked",
            "fit_blocking_reasons": [
                {
                    "code": FIT_GROUP_TOO_SMALL,
                    "message": (
                        f"组「{group_label}」只有 {len(points)} 个有效配对观测点；"
                        f"线性拟合至少需要 {MIN_POINTS_FOR_FIT} 个。"
                    ),
                    "dimension": "grouping",
                    "item": group_label,
                    "action": "provide_information",
                    "options": [],
                }
            ],
            "fit_confirmations_required": [],
            "fit_preflight": None,
            "fit_handoff": handoff,
            "fit_note": "观测点不足，未调用拟合代码；请补充原始观测后重试。",
        }
    try:
        from .fit import build_fit_preflight

        scoped_store = DatasetStore()
        scoped_store.add(DatasetTable(dataset=table.dataset, rows=list(rows)))
        fit_options = {
            key: value
            for key, value in dict(request.fit_options or {}).items()
            if key not in ("group_by", "group_label")
        }
        scoped_request = TaskRequest(
            box_id=context.box_id,
            question=f"预检查分组「{group_label}」的线性拟合",
            task_type="data_analysis",
            paper_ids=list(request.paper_ids),
            dataset_ids=[table.dataset.id],
            experiment_info_ids=list(request.experiment_info_ids),
            variable_mappings=[
                mapping.to_dict()
                for mapping in (x_mapping, y_mapping)
                if mapping is not None
            ],
            method="curve_fit",
            data_context=dict(request.data_context) if request.data_context else None,
            unit_conversions=[dict(item) for item in request.unit_conversions],
            fit_options=fit_options,
            user_id=request.user_id,
            request_id=new_id(),
        )
        preflight = build_fit_preflight(
            scoped_request,
            context=context,
            broker=broker,
            datasets=scoped_store,
            experiments=experiments,
            analyses=analyses,
        )
    except TaskError as exc:
        return {
            "fit_state": "blocked",
            "fit_blocking_reasons": [
                {
                    "code": exc.code,
                    "message": exc.message,
                    "dimension": "data_availability",
                    "item": group_label,
                    "action": "provide_information",
                    "options": [],
                }
            ],
            "fit_confirmations_required": [],
            "fit_preflight": None,
            "fit_handoff": handoff,
            "fit_note": "任务 5.5 的拟合预检查未能完成，未调用拟合代码。",
        }
    except Exception as exc:  # noqa: BLE001 - a group gate must not sink the analysis
        return {
            "fit_state": "blocked",
            "fit_blocking_reasons": [
                {
                    "code": FIT_PREFLIGHT_BLOCKED,
                    "message": "拟合预检查无法完成，未调用拟合代码。",
                    "dimension": "data_availability",
                    "item": group_label,
                    "action": "provide_information",
                    "options": [],
                    "details": {"reason": type(exc).__name__},
                }
            ],
            "fit_confirmations_required": [],
            "fit_preflight": None,
            "fit_handoff": handoff,
            "fit_note": "拟合预检查异常，已保留本组统计摘要与图表。",
        }

    blocking = [
        {
            "code": item.get("code"),
            "message": item.get("message"),
            "dimension": item.get("dimension"),
            "item": item.get("item"),
            "action": item.get("action"),
            "options": [dict(option) for option in item.get("options") or []],
        }
        for item in preflight.blocking_reasons
    ]
    confirmations = [
        {
            "id": item.get("id"),
            "field": item.get("field"),
            "prompt": item.get("prompt"),
            "reason": item.get("reason"),
            "options": [dict(option) for option in item.get("options") or []],
        }
        for item in preflight.confirmations_required
    ]
    raw_state = preflight.fit_state
    if preflight.blocked:
        fit_state = "blocked"
        fit_note = "任务 5.5 的预检查存在阻断项，本组未调用拟合代码。"
    else:
        fit_state = "awaiting_confirmation"
        fit_note = (
            "任务 5.5 预检查可用于本组；分开分析本身不执行拟合，"
            "需在拟合入口确认后单独运行。"
        )
        if not confirmations:
            confirmations = [
                {
                    "id": "execute_group_fit",
                    "field": "fit_confirmation",
                    "prompt": f"确认按组「{group_label}」单独执行线性拟合。",
                    "reason": "分开分析不自动调用拟合代码",
                    "options": [],
                }
            ]
    return {
        "fit_state": fit_state,
        "fit_blocking_reasons": blocking,
        "fit_confirmations_required": confirmations,
        "fit_preflight": {
            "preflight_id": preflight.preflight_id,
            "fit_state": raw_state,
            "fit_mode": preflight.fit_mode,
            "fingerprint": preflight.fingerprint,
            "snapshot": {
                "fingerprint": preflight.fingerprint,
                "preflight_id": preflight.preflight_id,
                "created_at": preflight.created_at,
            },
            "model": dict(preflight.model),
            "summary": preflight.summary,
            "comparability_status": preflight.comparability_status,
            "blocking_reasons": blocking,
            "confirmations_required": confirmations,
            "next_actions": [dict(item) for item in preflight.next_actions],
        },
        "fit_handoff": handoff,
        "fit_note": fit_note,
    }


def _empty_dataset_group(
    table: DatasetTable, selection: dict[str, Any]
) -> SeparateGroup:
    dataset = table.dataset
    return SeparateGroup(
        group_id=_stable_id("group", dataset.id, "__empty__"),
        label=f"数据集：{dataset.name}",
        source_type="dataset",
        source_ids=[dataset.id],
        dataset_id=dataset.id,
        status="empty",
        selection=selection,
        row_count=0,
        valid_count=0,
        fit_state="not_applicable",
        fit_note="该数据集没有数据行，未生成统计或图表。",
        method="无可分析数据",
        limitations=["该数据集没有数据行。"],
        warnings=[f"数据集「{dataset.name}」没有数据行。"],
        provenance={"dataset_id": dataset.id, "row_count": 0},
    )


# --- paper groups ------------------------------------------------------------


def _paper_group(
    record: ExperimentInfo, *, request: TaskRequest, broker: EvidenceBroker
) -> SeparateGroup:
    paper = broker.paper(record.paper_id) if record.paper_id else None
    paper_title = (paper.title if paper else None) or record.paper_id or "论文"
    label = (
        f"{paper_title} · {record.name}" if record.name else f"{paper_title} · 实验记录"
    )
    conditions = _paper_condition_entries(record)
    methods = [
        entry.raw_value or entry.name
        for entry in record.methods
        if entry.raw_value or entry.name
    ]
    sample_size = _paper_sample_size(record)
    if not isinstance(sample_size, (int, float)):
        sample_size = None
    else:
        sample_size = int(sample_size)
    reported_values = _reported_values(record)
    numeric = [
        item["normalized_value"]
        for item in reported_values
        if isinstance(item.get("normalized_value"), (int, float))
    ]
    units = {
        normalize_unit(item.get("unit")) or str(item.get("unit"))
        for item in reported_values
        if item.get("unit")
    }
    statistics: dict[str, Any] = {
        "n": len(numeric),
        "mean": None,
        "sd": None,
        "min": None,
        "max": None,
        "median": None,
        "unit": next(iter(units)) if len(units) == 1 else None,
        "column": None,
        "row_count": None,
        "valid_count": len(numeric),
        "observation_type": "reported_summary",
    }
    if numeric and len(units) <= 1:
        statistics.update(summarize_numbers(numeric))
        statistics.update(
            {
                "observation_type": "reported_summary",
                "reported_value_count": len(numeric),
            }
        )
    elif numeric:
        statistics["by_unit"] = {}
        for unit in sorted(units):
            values = [
                item["normalized_value"]
                for item in reported_values
                if isinstance(item.get("normalized_value"), (int, float))
                and (normalize_unit(item.get("unit")) or str(item.get("unit"))) == unit
            ]
            statistics["by_unit"][unit] = summarize_numbers(values)
        statistics["note"] = "论文报告值使用了多个单位，未合并成一个统计量。"
    evidence_ids = _record_evidence(record, broker)
    charts = _paper_charts(
        record=record,
        label=label,
        paper_title=paper_title,
        reported_values=reported_values,
        sample_size=sample_size,
        evidence_ids=evidence_ids,
    )
    fit_blocking = [
        {
            "code": FIT_SOURCE_IS_SUMMARY,
            "message": "该组只有论文报告的汇总值或拟合参数，不能当作原始观测点重新拟合。",
            "dimension": "data_availability",
            "item": "raw_observations",
            "action": "provide_information",
            "options": [],
        },
        {
            "code": FIT_NO_RAW_OBSERVATIONS,
            "message": "论文卡片中没有模型所需的原始 x/y 观测对，未调用拟合代码。",
            "dimension": "data_availability",
            "item": "raw_observations",
            "action": "provide_information",
            "options": [],
        },
    ]
    limitations = [
        "该组数值来自论文报告的汇总值或结果字段，不是原始观测点，不能重新拟合。",
        "该组不能与数据集或其他论文的数值拼成一个共同统计、共同曲线或跨来源拟合结果。",
        "并列展示论文报告值与数据侧结果不代表材料或研究条件的优劣。",
    ]
    if sample_size is None:
        limitations.append("论文未报告样本量或重复数，无法判断汇总值的样本范围。")
    if not conditions:
        limitations.append("论文卡片没有可核对的实验条件；未知条件不能视为与其他来源相同。")
    if record.review_status != "confirmed":
        limitations.append("论文实验卡片仍需人工核对，报告值以论文原文为准。")
    status = "analyzed" if (conditions or reported_values or record.variables) else "insufficient"
    return SeparateGroup(
        group_id=_stable_id("paper", record.id),
        label=label,
        source_type="experiment_info",
        source_ids=[record.id],
        paper_id=record.paper_id,
        experiment_info_id=record.id,
        analysis_basis="reported_summary",
        status=status,
        selection={
            "basis": "paper_card",
            "experiment_info_id": record.id,
            "paper_id": record.paper_id,
            "criteria": "每条实验信息记录单独成组；不把同一论文的不同记录合并。",
        },
        conditions=conditions,
        methods=list(dict.fromkeys(methods)),
        sample_scope={
            "sample_type": record.research_object,
            "source": _paper_materials_text(record),
            "pretreatment": None,
            "n": sample_size,
            "description": "；".join(
                value
                for value in (record.research_object, _paper_materials_text(record))
                if value
            )
            or None,
        },
        sample_size=sample_size,
        row_count=None,
        valid_count=len(numeric),
        variables={
            "reported": [
                {
                    "name": entry.name,
                    "role": entry.role,
                    "data_type": entry.data_type,
                    "unit": entry.normalized_unit or entry.unit,
                }
                for entry in record.variables
            ],
            "x": None,
            "y": None,
        },
        statistics=statistics,
        reported_values=reported_values,
        charts=charts,
        fit_state="blocked",
        fit_blocking_reasons=fit_blocking,
        fit_confirmations_required=[],
        fit_preflight=None,
        fit_handoff=None,
        fit_note="只有论文报告值，没有原始观测点，未调用拟合代码。",
        method="论文报告值摘要（非原始观测）",
        limitations=limitations,
        warnings=[],
        evidence_ids=evidence_ids,
        provenance={
            "paper_id": record.paper_id,
            "paper_title": paper_title,
            "experiment_info_id": record.id,
            "review_status": record.review_status,
            "conditions_count": len(record.conditions),
            "reported_value_count": len(reported_values),
        },
    )


def _failed_paper_group(item: dict[str, Any]) -> SeparateGroup:
    paper_id = item.get("paper_id")
    title = item.get("title") or paper_id
    return SeparateGroup(
        group_id=_stable_id("paper", paper_id, "unreadable"),
        label=str(title),
        source_type="paper",
        source_ids=[str(paper_id)] if paper_id else [],
        paper_id=paper_id,
        analysis_basis="reported_summary",
        status="unreadable",
        selection={"basis": "paper", "paper_id": paper_id},
        fit_state="blocked",
        fit_blocking_reasons=[
            {
                "code": FIT_NO_RAW_OBSERVATIONS,
                "message": "该论文没有可读取的实验信息或原始观测，未调用拟合代码。",
                "dimension": "data_availability",
                "item": "raw_observations",
                "action": "provide_information",
                "options": [],
            }
        ],
        fit_note="论文无法读取，未生成统计或图表。",
        method="无法读取",
        limitations=["该论文没有可读取的实验信息或数值，无法生成独立分析结果。"],
        warnings=[f"《{title}》无法读取：{item.get('error') or '没有可用实验信息'}。"],
        provenance={"paper_id": paper_id, "paper_title": title, "error": item.get("error")},
    )


def _paper_condition_entries(record: ExperimentInfo) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name, entries in _paper_conditions(record, set()).items():
        values: list[Any] = []
        evidence_ids: list[str] = []
        raw_values: list[str] = []
        units: set[str] = set()
        for entry in entries:
            values.extend(_entry_numbers(entry))
            if entry.raw_value:
                raw_values.append(entry.raw_value)
            evidence_ids.extend(entry.evidence_ids)
            unit = normalize_unit(entry.normalized_unit or entry.unit) or (
                entry.normalized_unit or entry.unit
            )
            if unit:
                units.add(str(unit))
        if not values and not raw_values:
            status = "not_recorded"
        elif any(
            not entry.raw_value and not _entry_numbers(entry) for entry in entries
        ):
            status = "unknown"
        elif len(set(map(str, values))) > 1 or len(set(raw_values)) > 1:
            status = "mixed"
        else:
            status = "reported"
        out.append(
            {
                "name": name,
                "label": _quantity_label(name),
                "raw_value": "；".join(dict.fromkeys(raw_values)) or None,
                "value": values[0]
                if values and len(set(map(str, values))) == 1
                else None,
                "values": values or list(dict.fromkeys(raw_values)),
                "unit": next(iter(units)) if len(units) == 1 else None,
                "units": sorted(units),
                "status": status,
                "source_type": "experiment_info",
                "source_id": record.id,
                "paper_id": record.paper_id,
                "experiment_info_id": record.id,
                "field": name,
                "evidence_ids": list(dict.fromkeys(evidence_ids)),
            }
        )
    return out


def _reported_values(record: ExperimentInfo) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in record.results:
        quantity = _entry_quantity(entry)
        unit = normalize_unit(entry.normalized_unit or entry.unit) or (
            entry.normalized_unit or entry.unit
        )
        out.append(
            {
                "name": entry.name,
                "label": _quantity_label(quantity) if quantity else entry.name,
                "quantity": quantity,
                "raw_value": entry.raw_value,
                "normalized_value": entry.normalized_value
                if isinstance(entry.normalized_value, (int, float))
                else None,
                "unit": unit,
                "raw_unit": entry.unit,
                "review_status": entry.review_status,
                "evidence_ids": list(entry.evidence_ids),
            }
        )
    return out


def _paper_charts(
    *,
    record: ExperimentInfo,
    label: str,
    paper_title: str,
    reported_values: Sequence[dict[str, Any]],
    sample_size: int | None,
    evidence_ids: Sequence[str],
) -> list[ChartSpec]:
    numeric = [
        item
        for item in reported_values
        if isinstance(item.get("normalized_value"), (int, float))
    ]
    if len(numeric) < 2 or sample_size is None:
        # A chart without a known sample size cannot satisfy the provenance rule;
        # the reported-value summary remains available instead.
        return []
    units = {
        normalize_unit(item.get("unit")) or str(item.get("unit"))
        for item in numeric
        if item.get("unit")
    }
    if len(units) > 1:
        return []
    unit = next(iter(units)) if units else None
    points = [
        {
            "label": item["label"],
            "value": item["normalized_value"],
            "evidence_ids": list(item.get("evidence_ids") or []),
        }
        for item in numeric[:MAX_REPORTED_CHART_VALUES]
    ]
    values = [item["normalized_value"] for item in numeric]
    return [
        ChartSpec(
            chart_type="reported_summary_bar",
            title=f"{label}：论文报告值（仅本组，非原始观测）",
            x_axis={"name": "报告指标", "unit": None},
            y_axis={
                "name": "报告值",
                "unit": unit,
                "range": [min(values), max(values)],
            },
            series=[
                {
                    "label": f"{paper_title} · {record.name or '实验记录'}",
                    "source_type": "experiment_info",
                    "paper_id": record.paper_id,
                    "experiment_info_id": record.id,
                    "group": label,
                    "points": points,
                    "values": values,
                    "n": sample_size,
                    "reported_value_count": len(numeric),
                    "unit": unit,
                    "value_range": [min(values), max(values)],
                    "observation_type": "reported_summary",
                    "evidence_ids": list(evidence_ids),
                }
            ],
            unit=unit,
            data_ref=f"experiment_info:{record.id}",
            description=(
                f"论文报告值对照（{len(numeric)} 个），不是原始观测点，"
                "不用于重新拟合曲线；每个值的出处见 series.points[].evidence_ids。"
            ),
            data_range={
                "x": [item["label"] for item in points],
                "y": [min(values), max(values)],
                "y_unit": unit,
            },
            filters=[
                {
                    "kind": "reported_values",
                    "paper_id": record.paper_id,
                    "experiment_info_id": record.id,
                    "rows": "论文/实验卡片中报告的汇总值",
                    "excluded_from_fit": True,
                }
            ],
            missing_handling={
                "policy": "只绘制卡片中报告且可标准化为同一单位的数值；未报告的值不补造。",
                "paper_id": record.paper_id,
            },
            point_count=len(numeric),
            sources=[
                {
                    "source_type": "experiment_info",
                    "source_id": record.id,
                    "paper_id": record.paper_id,
                    "experiment_info_id": record.id,
                    "label": paper_title,
                    "columns": [item["label"] for item in points],
                }
            ],
            notes=[
                "论文报告值只用于对照展示，不能当作原始观测点重新拟合。",
            ],
        )
    ]


def _record_evidence(record: ExperimentInfo, broker: EvidenceBroker) -> list[str]:
    collected: list[str] = list(record.evidence_ids)
    for entry in record.entries():
        collected.extend(entry.evidence_ids)
    for ids in record.field_evidence.values():
        collected.extend(ids)
    return [
        evidence_id
        for evidence_id in dict.fromkeys(collected)
        if broker.span(evidence_id) is not None
    ]


# --- reasons -----------------------------------------------------------------


def _separation_reasons(
    groups: Sequence[SeparateGroup],
    *,
    conversions: Sequence[dict[str, Any]] = (),
) -> list[SeparationReason]:
    reasons: list[SeparationReason] = []
    for group in groups:
        if group.selection.get("ungrouped"):
            reasons.append(
                _reason(
                    dimension="grouping",
                    item="group_identity",
                    item_label="分组归属",
                    status="unknown",
                    difference=(
                        f"组「{group.label}」的部分或全部分组标识为空，"
                        "无法确认这些行属于哪个实验组。"
                    ),
                    impact=(
                        "无法确认归属的行已单独成组，不能并入任何已命名的实验组，"
                        "也不能与其他组拼成一个共同统计。"
                    ),
                    groups=[group],
                )
            )
        if group.analysis_basis == "reported_summary" and group.status != "unreadable":
            reasons.append(
                _reason(
                    dimension="data_availability",
                    item="raw_observations",
                    item_label="原始观测",
                    status="reported_summary",
                    difference=f"组「{group.label}」只有论文报告的汇总值/结果字段。",
                    impact=(
                        "汇总值不是原始观测点，不能重新拟合，也不能与数据侧或其他来源"
                        "拼成一个共同统计或跨来源拟合结果。"
                    ),
                    groups=[group],
                    group_details=[
                        {
                            "group_id": group.group_id,
                            "observation_type": "reported_summary",
                            "reported_values": [
                                dict(item) for item in group.reported_values
                            ],
                            "values": _group_result_values(group),
                        }
                    ],
                )
            )
        if group.status in ("insufficient", "empty", "unreadable"):
            reasons.append(
                _reason(
                    dimension="data_availability",
                    item="usable_values",
                    item_label="可用数据",
                    status="unknown",
                    difference=f"组「{group.label}」没有可用的数值或结果（状态：{group.status}）。",
                    impact="该组无法生成统计摘要或图表；已保留来源与原因，等待补充数据。",
                    groups=[group],
                )
            )

    for index, left in enumerate(groups):
        for right in groups[index + 1 :]:
            reasons.extend(_pair_reasons(left, right, conversions=conversions))
    return _dedupe_reasons(reasons)


def _reason(
    *,
    dimension: str,
    item: str,
    item_label: str,
    status: str,
    difference: str,
    impact: str,
    groups: Sequence[SeparateGroup],
    blocking: bool = True,
    evidence_ids: Iterable[str] = (),
    group_details: Sequence[dict[str, Any]] | None = None,
) -> SeparationReason:
    detail_by_group = {
        str(detail.get("group_id")): detail for detail in group_details or []
    }
    group_payloads = []
    source_refs = []
    evidence: list[str] = list(evidence_ids)
    for group in groups:
        payload = {
            "group_id": group.group_id,
            "label": group.label,
            "source_type": group.source_type,
            "dataset_id": group.dataset_id,
            "paper_id": group.paper_id,
            "experiment_info_id": group.experiment_info_id,
            "sample_size": group.sample_size,
            "value": _primary_value(group),
            "unit": _primary_unit(group),
            "evidence_ids": list(group.evidence_ids)[:8],
        }
        payload.update(detail_by_group.get(group.group_id) or {})
        group_payloads.append(payload)
        source_refs.append(group.source_ref())
        evidence.extend(group.evidence_ids)
    return SeparationReason(
        dimension=dimension,
        item=item,
        item_label=item_label,
        status=status,
        difference=difference,
        impact=impact,
        groups=group_payloads,
        blocking=blocking,
        source_refs=source_refs,
        evidence_ids=list(dict.fromkeys(evidence)),
    )


def _primary_value(group: SeparateGroup) -> Any:
    if group.analysis_basis == "reported_summary":
        values = [
            item.get("normalized_value")
            for item in group.reported_values
            if isinstance(item.get("normalized_value"), (int, float))
        ]
        return values[0] if len(values) == 1 else (_values_text(values, _primary_unit(group)) if values else None)
    if group.statistics.get("mean") is not None:
        return group.statistics.get("mean")
    return None


def _primary_unit(group: SeparateGroup) -> str | None:
    if group.analysis_basis == "reported_summary":
        units = {
            normalize_unit(item.get("unit")) or str(item.get("unit"))
            for item in group.reported_values
            if item.get("unit")
        }
        return next(iter(units)) if len(units) == 1 else None
    unit = group.statistics.get("unit")
    return str(unit) if unit else None


def _pair_reasons(
    left: SeparateGroup,
    right: SeparateGroup,
    *,
    conversions: Sequence[dict[str, Any]] = (),
) -> list[SeparationReason]:
    out: list[SeparationReason] = []
    if left.source_ids != right.source_ids or left.source_type != right.source_type:
        out.append(
            _reason(
                dimension="source",
                item="data_source",
                item_label="数据来源",
                status="different_source",
                difference=(
                    f"组「{left.label}」（{left.source_type}）与组「{right.label}」"
                    f"（{right.source_type}）来自不同来源。"
                ),
                impact=(
                    "不同数据集、论文或实验记录不能仅因列名或数值相似而合并；"
                    "各自统计和图表分别呈现。"
                ),
                groups=[left, right],
            )
        )
    elif left.group_id != right.group_id:
        out.append(
            _reason(
                dimension="grouping",
                item="experiment_group",
                item_label="实验组",
                status="separated",
                difference=(
                    f"同一来源内按实验组分别分析：「{left.label}」与「{right.label}」。"
                ),
                impact=(
                    "各组是独立实验组；本次不把各组行拼成一个共同统计或共同曲线，"
                    "也不据此判断组间优劣。"
                ),
                groups=[left, right],
            )
        )

    meaning = _meaning_reason(left, right)
    if meaning:
        out.append(meaning)
    unit = _unit_reason(left, right, conversions=conversions)
    if unit:
        out.append(unit)
    out.extend(_condition_reasons(left, right))
    method = _method_reason(left, right)
    if method:
        out.append(method)
    scope = _scope_reason(left, right)
    if scope:
        out.append(scope)
    return out


def _meaning_reason(
    left: SeparateGroup, right: SeparateGroup
) -> SeparationReason | None:
    left_names = _variable_quantities(left)
    right_names = _variable_quantities(right)
    if not left_names or not right_names:
        return _reason(
            dimension="variable_meaning",
            item="result_variable",
            item_label="变量含义",
            status="unknown",
            difference=(
                f"组「{left.label}」与组「{right.label}」中至少一侧没有可确认的结果变量含义。"
            ),
            impact="变量含义未确认，不能假定两列是同一量，也不能合并统计。",
            groups=[left, right],
        )
    if left_names & right_names:
        return None
    return _reason(
        dimension="variable_meaning",
        item="result_variable",
        item_label="变量含义",
        status="mismatch",
        difference=(
            f"结果变量不同：组「{left.label}」为"
            f"{'、'.join(sorted(left_names))}；组「{right.label}」为"
            f"{'、'.join(sorted(right_names))}。"
        ),
        impact="不同变量不能作为同一统计量或同一拟合目标合并。",
        groups=[left, right],
        evidence_ids=_group_evidence(left) + _group_evidence(right),
        group_details=[
            {
                "group_id": group.group_id,
                "quantities": sorted(names),
                "value": _primary_value(group),
                "unit": _primary_unit(group),
            }
            for group, names in ((left, left_names), (right, right_names))
        ],
    )


def _variable_quantities(group: SeparateGroup) -> set[str]:
    if group.analysis_basis == "reported_summary":
        return {
            str(item.get("quantity"))
            for item in group.reported_values
            if item.get("quantity")
        }
    y = group.variables.get("y") or {}
    quantity = _quantity_from_text(str(y.get("standard_name") or y.get("column_name") or ""))
    return {quantity} if quantity else set()


def _comparison_quantities(group: SeparateGroup) -> set[str]:
    out = _variable_quantities(group)
    x = group.variables.get("x") or {}
    quantity = _quantity_from_text(str(x.get("standard_name") or x.get("column_name") or ""))
    if quantity:
        out.add(quantity)
    return out


def _unit_reason(
    left: SeparateGroup,
    right: SeparateGroup,
    *,
    conversions: Sequence[dict[str, Any]] = (),
) -> SeparationReason | None:
    left_by_quantity = _units_by_quantity(left)
    right_by_quantity = _units_by_quantity(right)
    common = set(left_by_quantity) & set(right_by_quantity)
    if common:
        left_units = {
            unit for quantity in common for unit in left_by_quantity[quantity]
        }
        right_units = {
            unit for quantity in common for unit in right_by_quantity[quantity]
        }
    else:
        left_units = {
            unit for units in left_by_quantity.values() for unit in units
        }
        right_units = {
            unit for units in right_by_quantity.values() for unit in units
        }
    if not left_units or not right_units:
        return _reason(
            dimension="unit",
            item="result_unit",
            item_label="单位",
            status="unknown",
            difference=(
                f"组「{left.label}」单位：{_units_text(left_units)}；"
                f"组「{right.label}」单位：{_units_text(right_units)}。"
            ),
            impact="缺少单位时无法确认数值含义，不能合并比较或拟合。",
            groups=[left, right],
        )
    incompatible: list[tuple[str, str, ConversionRule | None]] = []
    for left_unit in sorted(left_units):
        for right_unit in sorted(right_units):
            if same_unit(left_unit, right_unit):
                continue
            rule = conversion_rule(left_unit, right_unit)
            incompatible.append((left_unit, right_unit, rule))
    if not incompatible:
        return None
    if all(rule is not None for _left, _right, rule in incompatible):
        if all(
            _conversion_confirmed(left_unit, right_unit, conversions, left, right)
            for left_unit, right_unit, _rule in incompatible
        ):
            # A conversion the request explicitly confirmed is not an unresolved
            # unit difference. The groups still stay separate for provenance, but
            # the unit itself no longer blocks a future merge.
            return None
        return _reason(
            dimension="unit",
            item="result_unit",
            item_label="单位",
            status="conversion_required",
            difference=(
                f"单位不同：组「{left.label}」为 {_units_text(left_units)}；"
                f"组「{right.label}」为 {_units_text(right_units)}。"
                "存在受控换算规则，但本次未执行未确认的换算。"
            ),
            impact="如需合并，必须先确认单位换算；当前分别呈现各组原始单位。",
            groups=[left, right],
            group_details=[
                _unit_group_detail(left, left_units),
                _unit_group_detail(right, right_units),
            ],
        )
    return _reason(
        dimension="unit",
        item="result_unit",
        item_label="单位",
        status="mismatch",
        difference=(
            f"单位不一致：组「{left.label}」为 {_units_text(left_units)}；"
            f"组「{right.label}」为 {_units_text(right_units)}，"
            "且不在同一受控换算族内。"
        ),
        impact="不能换算为同一单位，禁止把两组数值合并计算或拟合。",
        groups=[left, right],
        group_details=[
            _unit_group_detail(left, left_units),
            _unit_group_detail(right, right_units),
        ],
    )


def _units_by_quantity(group: SeparateGroup) -> dict[str, set[str]]:
    if group.analysis_basis == "reported_summary":
        out: dict[str, set[str]] = {}
        for item in group.reported_values:
            quantity = item.get("quantity")
            unit = normalize_unit(item.get("unit")) or item.get("unit")
            if quantity and unit:
                out.setdefault(str(quantity), set()).add(str(unit))
        return out
    y = group.variables.get("y") or {}
    quantity = _quantity_from_text(str(y.get("standard_name") or y.get("column_name") or ""))
    unit = normalize_unit(group.statistics.get("unit")) or group.statistics.get("unit")
    return {str(quantity): {str(unit)}} if quantity and unit else {}


def _unit_group_detail(
    group: SeparateGroup, units: Iterable[str]
) -> dict[str, Any]:
    values = _group_result_values(group)
    return {
        "group_id": group.group_id,
        "value": values[0] if len(values) == 1 else None,
        "values": values,
        "unit": _units_text(units),
        "units": list(dict.fromkeys(str(unit) for unit in units)),
    }


def _group_result_values(group: SeparateGroup) -> list[Any]:
    if group.analysis_basis == "reported_summary":
        return [
            item.get("normalized_value")
            for item in group.reported_values
            if isinstance(item.get("normalized_value"), (int, float))
        ]
    for chart in group.charts:
        for series in chart.series:
            if isinstance(series.get("values"), list):
                return list(series["values"])
            points = series.get("points")
            if isinstance(points, list) and points:
                try:
                    return [float(point[1]) for point in points]
                except (TypeError, ValueError, IndexError):
                    continue
    return []


def _units_text(units: Iterable[str]) -> str:
    values = [str(unit) for unit in units]
    return "、".join(values) if values else "未记录"


def _conversion_confirmed(
    left_unit: str,
    right_unit: str,
    conversions: Sequence[dict[str, Any]],
    left: SeparateGroup,
    right: SeparateGroup,
) -> bool:
    left_key = normalize_unit(left_unit) or left_unit
    right_key = normalize_unit(right_unit) or right_unit
    dataset_ids = {group.dataset_id for group in (left, right) if group.dataset_id}
    columns = {
        str((group.variables.get("y") or {}).get("column_name"))
        for group in (left, right)
        if (group.variables.get("y") or {}).get("column_name")
    }
    paper_ids = {group.paper_id for group in (left, right) if group.paper_id}
    experiment_ids = {
        group.experiment_info_id
        for group in (left, right)
        if group.experiment_info_id
    }
    for item in conversions:
        if not isinstance(item, dict) or item.get("confirmed") is not True:
            continue
        if item.get("dataset_id") and str(item.get("dataset_id")) not in dataset_ids:
            continue
        if item.get("column_name") and str(item.get("column_name")) not in columns:
            continue
        if item.get("paper_id") and str(item.get("paper_id")) not in paper_ids:
            continue
        if (
            item.get("experiment_info_id")
            and str(item.get("experiment_info_id")) not in experiment_ids
        ):
            continue
        source = normalize_unit(str(item.get("from_unit") or "")) or str(
            item.get("from_unit") or ""
        )
        target = normalize_unit(str(item.get("to_unit") or "")) or str(
            item.get("to_unit") or ""
        )
        if {source, target} == {left_key, right_key}:
            return True
    return False


def _condition_reasons(
    left: SeparateGroup, right: SeparateGroup
) -> list[SeparationReason]:
    left_all = _condition_map(left)
    right_all = _condition_map(right)
    left_all.pop("experiment_group", None)
    right_all.pop("experiment_group", None)
    # The variables being analysed (the dataset's x/y columns) are the comparison
    # itself, never confounding conditions — task 5.4's rule, applied per group.
    excluded = _comparison_quantities(left) | _comparison_quantities(right)
    left_map = {
        name: entry for name, entry in left_all.items() if name not in excluded
    }
    right_map = {
        name: entry for name, entry in right_all.items() if name not in excluded
    }
    out: list[SeparationReason] = []
    if not left_map and not right_map:
        if not left_all and not right_all:
            return [
                _reason(
                    dimension="experimental_conditions",
                    item="conditions",
                    item_label="实验条件",
                    status="unknown",
                    difference=(
                        f"组「{left.label}」与组「{right.label}」都没有记录实验条件。"
                    ),
                    impact="未知条件不能视为一致，不能据此合并或推断可比性。",
                    groups=[left, right],
                )
            ]
        return []
    for name in sorted(set(left_map) | set(right_map)):
        left_entry = left_map.get(name)
        right_entry = right_map.get(name)
        label = _quantity_label(name) if name not in ("experiment_group",) else "实验组"
        if left_entry is None or right_entry is None:
            present = left_entry or right_entry
            missing_side = left if left_entry is None else right
            out.append(
                _reason(
                    dimension="experimental_conditions",
                    item=name,
                    item_label=label,
                    status="unknown",
                    difference=(
                        f"{label}：组「{(present or {}).get('_group_label') or '一侧'}」"
                        f"记录为 {_condition_text(present)}；"
                        f"组「{missing_side.label}」未记录。"
                    ),
                    impact="未报告的条件不视为与另一侧相同，相关组不能合并。",
                    groups=[left, right],
                    evidence_ids=_condition_evidence(present),
                    group_details=[
                        _condition_group_detail(left, left_entry),
                        _condition_group_detail(right, right_entry),
                    ],
                )
            )
            continue
        status, difference = _condition_diff(left_entry, right_entry)
        if status == "match":
            continue
        out.append(
            _reason(
                dimension="experimental_conditions",
                item=name,
                item_label=label,
                status=status,
                difference=(
                    f"{label}：组「{left.label}」为 {_condition_text(left_entry)}；"
                    f"组「{right.label}」为 {_condition_text(right_entry)}。"
                ),
                impact=difference,
                groups=[left, right],
                evidence_ids=_condition_evidence(left_entry)
                + _condition_evidence(right_entry),
                group_details=[
                    _condition_group_detail(left, left_entry),
                    _condition_group_detail(right, right_entry),
                ],
            )
        )
    return out


def _condition_map(group: SeparateGroup) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for entry in group.conditions:
        name = str(entry.get("name") or "")
        if not name:
            continue
        item = dict(entry)
        item["_group_label"] = group.label
        out[name] = item
    return out


def _condition_group_detail(
    group: SeparateGroup, entry: dict[str, Any] | None
) -> dict[str, Any]:
    if entry is None:
        return {
            "group_id": group.group_id,
            "value": None,
            "values": [],
            "unit": None,
            "raw_value": None,
            "status": "not_recorded",
        }
    return {
        "group_id": group.group_id,
        "value": entry.get("value"),
        "values": list(entry.get("values") or []),
        "unit": entry.get("unit"),
        "units": list(entry.get("units") or []),
        "raw_value": entry.get("raw_value"),
        "status": entry.get("status") or "reported",
    }


def _condition_text(entry: dict[str, Any] | None) -> str:
    if not entry:
        return "未记录"
    status = entry.get("status")
    if status == "not_recorded":
        return "未记录"
    values = entry.get("values")
    text = (
        _values_text(values, entry.get("unit"))
        if isinstance(values, list) and values
        else str(entry.get("raw_value"))
        if entry.get("raw_value") is not None
        else f"{_fmt(entry.get('value'))}{(' ' + str(entry.get('unit'))) if entry.get('unit') else ''}"
        if entry.get("value") is not None
        else "未记录"
    )
    if status == "unknown":
        return f"{text}（存在缺失，无法确认）"
    if status == "mixed":
        return f"{text}（组内不一致）"
    return text


def _condition_diff(
    left: dict[str, Any], right: dict[str, Any]
) -> tuple[str, str]:
    left_values = left.get("values") or []
    right_values = right.get("values") or []
    if left.get("status") in ("not_recorded", "mixed", "unknown") or right.get(
        "status"
    ) in ("not_recorded", "mixed", "unknown"):
        return "unknown", "条件值缺失或在一个组内不一致，不能视为一致。"
    left_unit = left.get("unit")
    right_unit = right.get("unit")
    if (left_unit is None) != (right_unit is None):
        return "unknown", "一侧条件没有记录单位，不能仅凭数值视为一致。"
    if _values_equal(left_values, right_values, left_unit, right_unit):
        return "match", ""
    if (
        left_unit
        and right_unit
        and not same_unit(left_unit, right_unit)
    ):
        rule = conversion_rule(left_unit, right_unit)
        if rule is not None:
            return (
                "conversion_required",
                "条件数值单位不同，需先确认换算规则才能判断是否一致。",
            )
        return "mismatch", "条件数值单位不在同一换算族，不能视为同一条件。"
    return "mismatch", "条件值不同，不能把两组视为同一实验条件。"


def _values_equal(
    left: Sequence[Any],
    right: Sequence[Any],
    left_unit: str | None,
    right_unit: str | None,
) -> bool:
    if not left or not right:
        return False
    if (left_unit is None) != (right_unit is None):
        return False
    if left_unit and right_unit and not same_unit(left_unit, right_unit):
        return False
    left_keys = {_normalized_value(value) for value in left}
    right_keys = {_normalized_value(value) for value in right}
    return left_keys == right_keys


def _normalized_value(value: Any) -> str:
    try:
        number = float(str(value).replace(" ", "").replace(",", ""))
    except (TypeError, ValueError):
        return _normalize_text(str(value))
    return f"{number:.6g}"


def _condition_evidence(entry: dict[str, Any] | None) -> list[str]:
    if not entry:
        return []
    return list(entry.get("evidence_ids") or [])


def _method_reason(
    left: SeparateGroup, right: SeparateGroup
) -> SeparationReason | None:
    left_methods = [method for method in left.methods if method]
    right_methods = [method for method in right.methods if method]
    if not left_methods or not right_methods:
        return _reason(
            dimension="measurement_method",
            item="method",
            item_label="测量方法",
            status="unknown",
            difference=(
                f"组「{left.label}」方法："
                f"{'、'.join(left_methods) if left_methods else '未记录'}；"
                f"组「{right.label}」方法："
                f"{'、'.join(right_methods) if right_methods else '未记录'}。"
            ),
            impact="缺少测量方法时不能确认两组数据是否由同一方法产生，不能合并。",
            groups=[left, right],
            group_details=[
                {"group_id": group.group_id, "methods": list(methods)}
                for group, methods in (
                    (left, left_methods),
                    (right, right_methods),
                )
            ],
        )
    if _texts_overlap(left_methods, right_methods):
        return None
    return _reason(
        dimension="measurement_method",
        item="method",
        item_label="测量方法",
        status="mismatch",
        difference=(
            f"测量方法不同：组「{left.label}」为 {'、'.join(left_methods)}；"
            f"组「{right.label}」为 {'、'.join(right_methods)}。"
        ),
        impact="测量方法存在实质差异，不能合并统计或拟合。",
        groups=[left, right],
        group_details=[
            {"group_id": group.group_id, "methods": list(methods)}
            for group, methods in ((left, left_methods), (right, right_methods))
        ],
    )


def _scope_reason(
    left: SeparateGroup, right: SeparateGroup
) -> SeparationReason | None:
    left_text = _scope_text(left.sample_scope)
    right_text = _scope_text(right.sample_scope)
    if not left_text or not right_text:
        return _reason(
            dimension="sample_scope",
            item="sample",
            item_label="样本范围",
            status="unknown",
            difference=(
                f"组「{left.label}」样本：{left_text or '未记录'}；"
                f"组「{right.label}」样本：{right_text or '未记录'}。"
            ),
            impact="样本类型、来源或前处理不明确时，不能确认两组是同一总体。",
            groups=[left, right],
            group_details=[
                {
                    "group_id": group.group_id,
                    "sample_scope": dict(group.sample_scope),
                    "sample_size": group.sample_size,
                }
                for group in (left, right)
            ],
        )
    if _normalize_text(left_text) == _normalize_text(right_text):
        return None
    return _reason(
        dimension="sample_scope",
        item="sample",
        item_label="样本范围",
        status="mismatch",
        difference=(
            f"样本范围不同：组「{left.label}」为 {left_text}；"
            f"组「{right.label}」为 {right_text}。"
        ),
        impact="样本群体不同，不能直接合并为同一统计量；应分别分析。",
        groups=[left, right],
        group_details=[
            {
                "group_id": group.group_id,
                "sample_scope": dict(group.sample_scope),
                "sample_size": group.sample_size,
            }
            for group in (left, right)
        ],
    )


def _scope_text(scope: dict[str, Any]) -> str | None:
    text = scope.get("description")
    if text:
        return str(text)
    parts = [
        str(scope.get(key))
        for key in ("sample_type", "source", "pretreatment")
        if scope.get(key)
    ]
    return "；".join(parts) if parts else None


def _dedupe_reasons(
    reasons: Sequence[SeparationReason],
) -> list[SeparationReason]:
    out: list[SeparationReason] = []
    seen: set[tuple[str, str, tuple[str, ...], str]] = set()
    for reason in reasons:
        key = (
            reason.dimension,
            reason.item,
            tuple(sorted(str(item.get("group_id")) for item in reason.groups)),
            reason.status,
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(reason)
    return out


def _group_evidence(group: SeparateGroup) -> list[str]:
    return list(group.evidence_ids)


# --- required information ----------------------------------------------------


def _required_information(
    groups: Sequence[SeparateGroup],
    reasons: Sequence[SeparationReason],
) -> list[RequiredInformation]:
    items: list[RequiredInformation] = []

    for group in groups:
        if group.fit_state == "blocked":
            for reason in group.fit_blocking_reasons:
                code = str(reason.get("code") or "")
                field = _FIT_FIELD_BY_CODE.get(code, "fit_data")
                items.append(
                    RequiredInformation(
                        field=field,
                        prompt=_fit_prompt(code, group, reason),
                        reason=str(reason.get("message") or "拟合预检查未通过"),
                        dimension="data_availability"
                        if code in (FIT_SOURCE_IS_SUMMARY, FIT_NO_RAW_OBSERVATIONS)
                        else "grouping",
                        scope="group",
                        group_ids=[group.group_id],
                        source_refs=[group.source_ref()],
                        evidence_ids=list(group.evidence_ids),
                        blocks=["fit"],
                        priority="high",
                    )
                )
            if not group.fit_blocking_reasons:
                items.append(
                    RequiredInformation(
                        field="fit_data",
                        prompt=f"组「{group.label}」的拟合条件未满足，请补充原始观测或模型变量。",
                        reason="拟合预检查阻断",
                        dimension="data_availability",
                        scope="group",
                        group_ids=[group.group_id],
                        source_refs=[group.source_ref()],
                        evidence_ids=list(group.evidence_ids),
                        blocks=["fit"],
                        priority="high",
                    )
                )
        elif group.fit_state == "awaiting_confirmation":
            items.append(
                RequiredInformation(
                    field="fit_confirmation",
                    prompt=(
                        f"组「{group.label}」已生成拟合预检查；如需拟合，请逐项确认模型、"
                        "映射、单位、分组与范围后再单独执行。"
                    ),
                    reason="分开分析不自动调用拟合代码",
                    dimension="data_availability",
                    scope="group",
                    group_ids=[group.group_id],
                    source_refs=[group.source_ref()],
                    evidence_ids=list(group.evidence_ids),
                    blocks=["fit"],
                    priority="medium",
                )
            )

    for reason in reasons:
        field = (
            "group_identity"
            if reason.item == "group_identity"
            else _FIELD_BY_DIMENSION.get(reason.dimension, "fit_data")
        )
        prompt, reason_text = _reason_prompt(reason)
        blocks = ["merge"]
        if reason.dimension == "data_availability":
            blocks = ["merge", "fit"]
        items.append(
            RequiredInformation(
                field=field,
                prompt=prompt,
                reason=reason_text,
                dimension=reason.dimension,
                scope="cross_group",
                group_ids=[str(item.get("group_id")) for item in reason.groups],
                source_refs=[dict(item) for item in reason.source_refs],
                evidence_ids=list(reason.evidence_ids),
                blocks=blocks,
                priority="high" if reason.status == "mismatch" else "medium",
                reason_ids=[reason.reason_id],
            )
        )

    for group in groups:
        if group.status in ("insufficient", "empty") and group.fit_state == "not_applicable":
            items.append(
                RequiredInformation(
                    field="variable_mappings",
                    prompt=f"组「{group.label}」没有映射到数值结果列，请补充变量映射或数据。",
                    reason="该组没有可计算统计的数值列",
                    dimension="data_availability",
                    scope="group",
                    group_ids=[group.group_id],
                    source_refs=[group.source_ref()],
                    evidence_ids=list(group.evidence_ids),
                    blocks=["analysis"],
                    priority="high",
                )
            )
    return _dedupe_required(items)


def _fit_prompt(
    code: str, group: SeparateGroup, reason: dict[str, Any]
) -> str:
    if code == FIT_GROUP_TOO_SMALL:
        return f"组「{group.label}」的观测点不足，请补充至少 {MIN_POINTS_FOR_FIT} 个有效 x/y 观测点。"
    if code in (FIT_SOURCE_IS_SUMMARY, FIT_NO_RAW_OBSERVATIONS):
        return (
            f"组「{group.label}」只有汇总值或没有原始观测点；"
            "请补充原始时间序列/观测表，或改用数据侧原始数据单独拟合。"
        )
    if code == "FIT_UNIT_UNKNOWN":
        return f"组「{group.label}」缺少可识别的单位，请补充自变量和因变量的单位。"
    if code == "FIT_UNIT_INCOMPATIBLE":
        return f"组「{group.label}」的单位无法按受控规则换算，请统一单位或确认变量关系。"
    if code == "FIT_GROUPING_REQUIRED":
        return f"组「{group.label}」内仍有变化的实验条件，请选择分组列或改为分别拟合。"
    if code == "FIT_MODEL_UNSUPPORTED":
        return f"组「{group.label}」请求的模型尚未接入，请选择线性最小二乘模型。"
    return str(reason.get("message") or f"组「{group.label}」的拟合预检查需要补充信息。")


def _reason_prompt(reason: SeparationReason) -> tuple[str, str]:
    labels = "、".join(f"「{item.get('label')}」" for item in reason.groups)
    if reason.item == "group_identity":
        return (
            f"请补充 {labels} 缺失的分组标识（组别列或样品编号），并确认这些行属于哪个实验组。",
            reason.difference,
        )
    if reason.dimension == "unit":
        return (
            f"请为 {labels} 补充或统一结果变量的单位，并确认是否需要换算；未确认前不合并。",
            reason.difference,
        )
    if reason.dimension == "variable_meaning":
        return (
            f"请确认 {labels} 的结果变量是否指同一种量，并补充变量映射。",
            reason.difference,
        )
    if reason.dimension == "experimental_conditions":
        return (
            f"请补充或确认 {labels} 的实验条件（温度、pH、浓度、剂量、时间等）及单位。",
            reason.difference,
        )
    if reason.dimension == "measurement_method":
        return (
            f"请补充或确认 {labels} 的测量方法与样本处理方式。",
            reason.difference,
        )
    if reason.dimension == "sample_scope":
        return (
            f"请补充或确认 {labels} 的样本类型、来源、前处理和样本量。",
            reason.difference,
        )
    if reason.dimension == "source":
        return (
            f"如需跨来源合并 {labels}，请提供原始观测、统一样本范围和同一测量方法；"
            "否则保持分别分析。",
            reason.difference,
        )
    if reason.dimension == "grouping":
        return (
            f"如需合并 {labels}，请明确合并依据与共同实验条件；当前按实验组分别呈现。",
            reason.difference,
        )
    if reason.dimension == "data_availability":
        return (
            f"请为 {labels} 补充原始观测点或可分析数值；论文汇总值不能当作原始数据重新拟合。",
            reason.difference,
        )
    return (f"请补充 {labels} 的差异信息后再考虑合并。", reason.difference)


def _dedupe_required(
    items: Sequence[RequiredInformation],
) -> list[RequiredInformation]:
    out: list[RequiredInformation] = []
    seen: dict[tuple[str, str, tuple[str, ...], tuple[str, ...]], RequiredInformation] = {}
    for item in items:
        key = (
            item.field,
            str(item.dimension),
            tuple(sorted(item.group_ids)),
            tuple(sorted(item.blocks)),
        )
        existing = seen.get(key)
        if existing is None:
            seen[key] = item
            out.append(item)
            continue
        for reason_id in item.reason_ids:
            if reason_id not in existing.reason_ids:
                existing.reason_ids.append(reason_id)
        for evidence_id in item.evidence_ids:
            if evidence_id not in existing.evidence_ids:
                existing.evidence_ids.append(evidence_id)
    return out


def _link_required_information(
    reasons: Sequence[SeparationReason],
    groups: Sequence[SeparateGroup],
    required: Sequence[RequiredInformation],
) -> None:
    by_reason: dict[str, list[str]] = {}
    for item in required:
        for reason_id in item.reason_ids:
            by_reason.setdefault(reason_id, []).append(item.item_id)
    for reason in reasons:
        reason.required_information_ids = by_reason.get(reason.reason_id, [])
    by_group: dict[str, list[str]] = {}
    for item in required:
        for group_id in item.group_ids:
            by_group.setdefault(group_id, []).append(item.item_id)
    for group in groups:
        group.required_information_ids = list(dict.fromkeys(by_group.get(group.group_id, [])))


# --- summary and status ------------------------------------------------------


def _overall_status(
    groups: Sequence[SeparateGroup], reasons: Sequence[SeparationReason]
) -> str:
    if any(
        reason.status == "mismatch" and reason.blocking for reason in reasons
    ):
        return "not_comparable"
    if any(
        reason.status
        in (
            "conversion_required",
            "unknown",
            "reported_summary",
            "different_source",
            "separated",
        )
        and reason.blocking
        for reason in reasons
    ):
        return "needs_confirmation"
    if len(groups) > 1:
        return "needs_confirmation"
    return "comparable"


def _summary(
    groups: Sequence[SeparateGroup],
    reasons: Sequence[SeparationReason],
    required: Sequence[RequiredInformation],
    status: str,
) -> str:
    dataset_groups = [group for group in groups if group.source_type == "dataset"]
    paper_groups = [group for group in groups if group.source_type == "experiment_info"]
    head = (
        f"按来源与已知实验条件将资料划分为 {len(groups)} 个独立分析组"
        f"（数据集 {len(dataset_groups)} 组、论文实验记录 {len(paper_groups)} 组），"
        "各组统计和图表分别给出，未合并为共同统计、共同曲线或跨来源拟合结果。"
    )
    if status == "not_comparable":
        head += "总体判断为不可比：存在明确的单位、变量含义或实验条件差异。"
    elif status == "needs_confirmation":
        head += "总体判断为待确认：存在未报告条件、单位换算或只有汇总值等差异。"
    else:
        head += "本次按请求分别呈现，未进行跨组结论。"
    differences = [
        reason.difference
        for reason in reasons
        if reason.status != "separated"
    ][:3]
    if differences:
        head += "主要分开原因：" + "；".join(differences) + "。"
    prompts = [item.prompt for item in required[:3]]
    if prompts:
        head += "后续需补：" + "；".join(prompts) + "。"
    if not any(group.fit_state == "completed" for group in groups):
        head += "本次未调用拟合代码；只有通过任务 5.5 确认的组才可单独拟合。"
    return head


def _limitations(
    groups: Sequence[SeparateGroup], reasons: Sequence[SeparationReason]
) -> list[str]:
    out = [
        "本次是分组分别分析，不构成合并估计；各组样本量、条件、来源和适用范围见 analysis_groups。",
        "并列展示各组结果不代表不同材料、样品或研究条件的优劣，也不构成组间显著性结论。",
        "各图表只包含一个组的数据；没有跨组共同曲线、共同统计或跨来源拟合参数。",
        "未知或缺失的实验条件未视为一致，相关组保持分开。",
    ]
    if not any(group.fit_state == "completed" for group in groups):
        out.append("本次未执行任何拟合；分组结果中的 fit_state 只说明该组通过或阻断于任务 5.5 的预检查。")
    for group in groups:
        out.extend(f"[{group.label}] {text}" for text in group.limitations)
    for reason in reasons:
        if reason.status in ("mismatch", "unknown", "reported_summary"):
            out.append(f"[{reason.dimension_label}] {reason.impact}")
    return list(dict.fromkeys(out))


def _warnings(
    tables: Sequence[DatasetTable],
    groups: Sequence[SeparateGroup],
    paper_warnings: Sequence[str],
) -> list[str]:
    warnings: list[str] = list(paper_warnings)
    for table in tables:
        warnings.extend(
            f"数据集「{table.dataset.name}」导入提示：{item}"
            for item in table.dataset.warnings
        )
    for group in groups:
        warnings.extend(group.warnings)
        if group.status in ("insufficient", "empty", "unreadable"):
            warnings.append(
                f"组「{group.label}」未生成可用数值结果（状态：{group.status}），"
                "已保留来源和原因。"
            )
    return list(dict.fromkeys(warnings))


def _metrics(groups: Sequence[SeparateGroup]) -> list[dict[str, Any]]:
    metrics: list[dict[str, Any]] = []
    for group in groups:
        if group.analysis_basis == "reported_summary":
            for item in group.reported_values:
                if not isinstance(item.get("normalized_value"), (int, float)):
                    continue
                metrics.append(
                    {
                        "name": f"{group.label}.{item.get('label') or item.get('name')}",
                        "value": item.get("normalized_value"),
                        "unit": item.get("unit"),
                        "paper_id": group.paper_id,
                        "experiment_info_id": group.experiment_info_id,
                        "group": group.label,
                        "group_id": group.group_id,
                        "source_type": group.source_type,
                        "observation_type": "reported_summary",
                        "sample_size": group.sample_size,
                    }
                )
            continue
        statistics = group.statistics
        for name in ("n", "mean", "sd", "min", "max", "median"):
            value = statistics.get(name)
            if value is None and name != "n":
                continue
            metrics.append(
                {
                    "name": f"{group.label}.{name}",
                    "value": value,
                    "unit": statistics.get("unit") if name != "n" else None,
                    "dataset_id": group.dataset_id,
                    "group": group.label,
                    "group_id": group.group_id,
                    "source_type": group.source_type,
                    "observation_type": group.analysis_basis,
                    "sample_size": statistics.get("n"),
                }
            )
    return metrics


def _collect_evidence(
    groups: Sequence[SeparateGroup], broker: EvidenceBroker
) -> list[str]:
    out: list[str] = []
    for group in groups:
        out.extend(group.evidence_ids)
    return [
        evidence_id
        for evidence_id in dict.fromkeys(out)
        if broker.span(evidence_id) is not None
    ]


def _title(
    tables: Sequence[DatasetTable], records: Sequence[ExperimentInfo]
) -> str:
    names = [table.dataset.name for table in tables]
    names.extend(record.name or record.paper_id or record.id for record in records)
    return "分组分别分析：" + ("、".join(names) if names else "盒内资料")


# --- refusals and options ----------------------------------------------------


def _refused(
    request: TaskRequest,
    context: BoxContext,
    code: str,
    needs: Sequence[NeedsInput],
    *,
    details: dict[str, Any] | None = None,
    message: str | None = None,
) -> TaskResult:
    merged = dict(details or {})
    merged.setdefault("box_id", context.box_id)
    merged.setdefault("missing", [item.field for item in needs])
    error = TaskError(code, message=message, details=merged).error_info
    return TaskResult.refused(
        task_type="data_analysis",
        box_id=context.box_id,
        error=error,
        needs_input=list(needs),
        request_id=request.request_id,
    )


def _mapping_prompt(tables: Sequence[DatasetTable]) -> NeedsInput:
    return NeedsInput(
        field="variable_mappings.value",
        prompt="分开分析需要指定结果变量（数值列）；如需作图或拟合，还请指定自变量。",
        reason="未提供变量映射",
        task_type="data_analysis",
        options=_column_options(tables, numeric_only=True),
    )


def _column_options(
    tables: Sequence[DatasetTable], *, numeric_only: bool = False
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for table in tables:
        out.extend(
            {
                **option,
                "dataset_id": table.dataset.id,
                "dataset_name": table.dataset.name,
            }
            for option in column_options(table.dataset, numeric_only=numeric_only)
        )
    return out


def _dataset_options(
    datasets: DatasetStore | None, box_id: str
) -> list[dict[str, Any]]:
    if datasets is None:
        return []
    return [
        {"kind": "dataset", "dataset_id": item.id, "label": item.name}
        for item in datasets.list(box_id)
    ]


def _paper_options(broker: EvidenceBroker, box_id: str) -> list[dict[str, Any]]:
    return [
        {"kind": "paper", "paper_id": item.id, "label": item.title or item.id}
        for item in broker.papers.papers(box_id)
    ]


def _source_options(
    datasets: DatasetStore | None,
    broker: EvidenceBroker,
    box_id: str,
) -> list[dict[str, Any]]:
    return [*_dataset_options(datasets, box_id), *_paper_options(broker, box_id)]
