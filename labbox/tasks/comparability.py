"""Task 5.4 — 条件与单位核对 (comparability_check).

The brief for this task is a list of things that must *not* happen:

* a shared column name is not proof of the same measurement;
* a dimension that the user is actively comparing (their x variable) is not a
  confounding condition;
* a unit that differs is not converted just because a formula could be written —
  it is converted only when the request confirms a controlled rule;
* an unreported condition is not treated as if it matched;
* another box's paper, card or dataset never supplies either side.

So the handler produces one :class:`ComparisonCheck` per item, each carrying the
left/right field, value, unit, source and evidence ids, a per-item status, the
difference and its impact. ``AnalysisResult.comparability_status`` is then a
roll-up of those rows: any substantive conflict is ``not_comparable``, anything
still waiting on the user is ``needs_confirmation``, and only rows that are all
verified become ``comparable``.

The data side is the box's CSV (its columns + task 5.2's data summary when one is
stored), the paper side is task 3.6's ``ExperimentInfo`` records. Numeric values on
the paper side are quoted from the card; no number is read back out of a model
answer. Unit arithmetic lives in :mod:`labbox.tasks.units` and is applied only for
a conversion the caller explicitly confirmed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.boxscope.context import BoxContext
from labbox.boxscope.errors import CROSS_BOX_REFERENCE
from labbox.experiments.card import MISSING_VALUE, label_for
from labbox.extraction.extractor import extract_from_store
from labbox.extraction.models import ExperimentInfo, StructuredValue
from labbox.extraction.values import parse_quantity
from labbox.parsing.models import ProcessingStatus, new_id

from .analysis import (
    COMPARABILITY_CHECK,
    SUMMARY,
    AnalysisResult,
    AnalysisStore,
    VariableMapping,
    _mapping_objects,
)
from .datasets import DatasetStore, DatasetTable, column_unit, find_column, numeric_column
from .errors import (
    TASK_COLUMN_NOT_FOUND,
    TASK_DATASET_NOT_IN_BOX,
    TASK_INPUT_REQUIRED,
    TASK_NO_EVIDENCE,
    TASK_VARIABLE_MAPPING_INCOMPLETE,
    TaskError,
)
from .evidence import EvidenceBroker
from .models import NeedsInput, TaskRequest, TaskResult
from .units import (
    ConversionRule,
    conversion_rule,
    convert_values,
    is_known,
    normalize_unit,
    same_unit,
    unit_family,
)

# Per-row statuses from the task brief. `conversion_required` is deliberately
# distinct from `mismatch`: a reliable rule exists but the user has not applied it.
CHECK_STATUSES = (
    "match",
    "conversion_required",
    "needs_confirmation",
    "mismatch",
    "not_reported",
)

DIMENSIONS = (
    "variable_meaning",
    "unit",
    "experimental_conditions",
    "measurement_method",
    "sample_scope",
)

DIMENSION_LABELS = {
    "variable_meaning": "变量含义",
    "unit": "单位",
    "experimental_conditions": "实验条件",
    "measurement_method": "测量方法",
    "sample_scope": "样本范围",
}

STATUS_LABELS = {
    "match": "一致",
    "conversion_required": "需按规则换算",
    "needs_confirmation": "待确认",
    "mismatch": "不匹配",
    "not_reported": "未报告",
}

ACTION_LABELS = {
    "proceed": "可继续比较",
    "confirm_mapping": "请确认变量映射",
    "confirm_conversion": "请确认单位换算",
    "group_by_condition": "需按条件分组",
    "separate_analysis": "分别呈现，不合并",
    "provide_information": "需补充信息",
    "stop": "停止合并比较或拟合",
}

# Canonical quantity names and the spellings/aliases the repository already emits
# or a CSV header commonly uses. Aliases never merge distinct measurements:
# `pyrolysis_temperature` is not `temperature`, and `concentration` is not
# `initial_concentration`.
QUANTITY_ALIASES: dict[str, str] = {
    "temperature": "temperature",
    "temperaturec": "temperature",
    "温度": "temperature",
    "反应温度": "temperature",
    "吸附温度": "temperature",
    "ph": "ph",
    "phvalue": "ph",
    "酸碱度": "ph",
    "initialconcentration": "initial_concentration",
    "初始浓度": "initial_concentration",
    "初始浓度mg/l": "initial_concentration",
    "concentration": "concentration",
    "浓度": "concentration",
    "contacttime": "contact_time",
    "time": "contact_time",
    "duration": "contact_time",
    "接触时间": "contact_time",
    "反应时间": "contact_time",
    "吸附时间": "contact_time",
    "adsorbentdose": "adsorbent_dose",
    "dose": "adsorbent_dose",
    "投加量": "adsorbent_dose",
    "用量": "adsorbent_dose",
    "剂量": "adsorbent_dose",
    "agitationspeed": "agitation_speed",
    "shakingspeed": "agitation_speed",
    "stirringspeed": "agitation_speed",
    "转速": "agitation_speed",
    "搅拌速度": "agitation_speed",
    "震动速度": "agitation_speed",
    "solutionvolume": "solution_volume",
    "volume": "solution_volume",
    "溶液体积": "solution_volume",
    "体积": "solution_volume",
    "samplesize": "sample_size",
    "样本量": "sample_size",
    "replicates": "replicates",
    "replicate": "replicates",
    "重复数": "replicates",
    "重复次数": "replicates",
    "equilibriumcapacity": "equilibrium_capacity",
    "adsorptioncapacity": "equilibrium_capacity",
    "平衡吸附量": "equilibrium_capacity",
    "吸附量": "equilibrium_capacity",
    "removalefficiency": "removal_efficiency",
    "removalrate": "removal_efficiency",
    "去除率": "removal_efficiency",
    "removalpercentage": "removal_efficiency",
    "correlationcoefficient": "correlation_coefficient",
    "coefficientofdetermination": "correlation_coefficient",
    "拟合优度": "correlation_coefficient",
    "拟合优度r2": "correlation_coefficient",
    "r2": "correlation_coefficient",
    "particlesize": "particle_size",
    "粒径": "particle_size",
    "atmosphere": "atmosphere",
    "气氛": "atmosphere",
    "cycletime": "cycle_number",
    "cyclenumber": "cycle_number",
    "循环次数": "cycle_number",
    "rateconstant": "rate_constant",
    "速率常数": "rate_constant",
    "pyrolysistemperature": "pyrolysis_temperature",
    "热解温度": "pyrolysis_temperature",
    "pyrolysistime": "pyrolysis_time",
    "热解时间": "pyrolysis_time",
    "phadjustment": "ph_adjustment",
    "ph调节": "ph_adjustment",
}

CONDITION_QUANTITIES = frozenset(
    {
        "temperature",
        "ph",
        "initial_concentration",
        "concentration",
        "contact_time",
        "adsorbent_dose",
        "solution_volume",
        "agitation_speed",
        "particle_size",
        "atmosphere",
        "cycle_number",
        "pyrolysis_temperature",
        "pyrolysis_time",
        "sample_size",
        "replicates",
    }
)

# Conditions that are conventionally reported without a unit. Every other
# condition needs a unit before its numbers can be compared.
UNITLESS_CONDITIONS = frozenset({"ph"})

METHOD_ALIASES: dict[str, str] = {
    "batchexperiment": "batch_experiment",
    "batchadsorption": "batch_experiment",
    "batchtest": "batch_experiment",
    "batchexperiments": "batch_experiment",
    "批次实验": "batch_experiment",
    "吸附实验": "batch_experiment",
    "振荡实验": "batch_experiment",
    "静态实验": "batch_experiment",
    "phadjustment": "ph_adjustment",
    "ph调节": "ph_adjustment",
    "kineticmodel": "kinetic_model",
    "动力学模型": "kinetic_model",
    "isothermmodel": "isotherm_model",
    "等温模型": "isotherm_model",
    "regenerationmethod": "regeneration_method",
    "再生方法": "regeneration_method",
    "characterisationtechnique": "characterisation_technique",
    "表征": "characterisation_technique",
}

_NUMBERS_IN_TEXT = re.compile(r"[+-]?\d+(?:[.,]\d+)?")


@dataclass
class ComparisonCheck:
    """One item of the five-dimension audit; JSON-shaped for the UI."""

    dimension: str
    item: str
    item_label: str
    status: str
    left: dict[str, Any]
    right: dict[str, Any]
    difference: str
    impact: str
    action: str
    display_headline: str
    blocking: bool = True
    conversion: dict[str, Any] | None = None
    evidence_ids: list[str] = field(default_factory=list)
    check_id: str = field(default_factory=new_id)

    @property
    def dimension_label(self) -> str:
        return DIMENSION_LABELS.get(self.dimension, self.dimension)

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "dimension": self.dimension,
            "dimension_label": self.dimension_label,
            "item": self.item,
            "item_label": self.item_label,
            "status": self.status,
            "status_label": self.status_label,
            "blocking": self.blocking,
            "left": dict(self.left),
            "right": dict(self.right),
            "difference": self.difference,
            "impact": self.impact,
            "action": self.action,
            "action_label": ACTION_LABELS.get(self.action, self.action),
            "display": {
                "headline": self.display_headline,
                "detail": self.difference,
            },
            "conversion": dict(self.conversion) if self.conversion else None,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass
class ComparabilityOutcome:
    checks: list[ComparisonCheck]
    status: str
    summary: str
    limitations: list[str]
    notes: list[str]
    warnings: list[str]


# --- public handler ----------------------------------------------------------


def run_comparability_check(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    datasets: DatasetStore,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
    store: AnalysisStore | None = None,
    data_context: dict[str, Any] | None = None,
    conversions: Sequence[dict[str, Any]] = (),
    persist: bool = True,
) -> TaskResult:
    """Run a box-scoped comparability check and persist section 9's result.

    ``data_context`` describes only the *data side* (batch method, sample metadata,
    conditions not encoded as a CSV column). It may not describe the paper side:
    paper facts have to come from ``ExperimentInfo`` with evidence ids.
    ``conversions`` is the explicit list of confirmed conversions; without one, a
    unit difference stays ``conversion_required``.
    """

    if not request.dataset_ids:
        return _refused(
            request,
            context,
            TASK_INPUT_REQUIRED,
            [
                NeedsInput(
                    field="dataset_ids",
                    prompt="要核对哪一份数据与论文条件是否可比？",
                    reason="请求未指定数据集",
                    task_type="data_analysis",
                    options=[
                        {"kind": "dataset", "dataset_id": item.id, "label": item.name}
                        for item in datasets.list(context.box_id)
                    ],
                )
            ],
        )

    tables: list[DatasetTable] = []
    for dataset_id in request.dataset_ids:
        table = datasets.get(dataset_id, context.box_id)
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
                    )
                ],
                details={"dataset_id": dataset_id},
            )
        tables.append(table)

    mappings, problems = _mapping_objects(request.variable_mappings, tables)
    if not request.variable_mappings:
        problems = [_mapping_prompt(tables)]
    if problems:
        return _refused(
            request,
            context,
            TASK_VARIABLE_MAPPING_INCOMPLETE,
            problems,
            details={"missing": [item.field for item in problems]},
        )
    for mapping in mappings:
        table = _table_for(tables, mapping.dataset_id)
        if find_column(table.dataset, mapping.column_name) is None:  # pragma: no cover
            return _refused(
                request,
                context,
                TASK_COLUMN_NOT_FOUND,
                [
                    NeedsInput(
                        field=f"variable_mappings.{mapping.role}",
                        prompt=f"数据集中找不到列「{mapping.column_name}」，请重新选择。",
                        reason="列名不存在",
                        task_type="data_analysis",
                    )
                ],
            )

    records, paper_warnings, refusal = _paper_records(
        request,
        context=context,
        broker=broker,
        experiments=experiments,
        persist=persist,
    )
    if refusal is not None:
        return refusal

    outcome = build_comparability(
        tables=tables,
        mappings=mappings,
        records=records,
        context=context,
        broker=broker,
        analyses=analyses,
        data_context=data_context or {},
        conversions=conversions,
    )
    outcome.warnings = paper_warnings + outcome.warnings

    warnings = list(dict.fromkeys(outcome.warnings))
    limitations = list(dict.fromkeys(outcome.limitations))
    evidence_ids = list(
        dict.fromkeys(
            evidence_id
            for check in outcome.checks
            for evidence_id in check.evidence_ids
            if broker.span(evidence_id) is not None
        )
    )
    for evidence_id in evidence_ids:
        broker.cite_evidence(evidence_id, relevance=0.6)

    paper_ids = list(dict.fromkeys(record.paper_id for record in records if record.paper_id))
    experiment_ids = [record.id for record in records]
    result = AnalysisResult(
        id=new_id(),
        box_id=context.box_id,
        title=_title(tables, records),
        analysis_type=COMPARABILITY_CHECK,
        dataset_ids=[table.dataset.id for table in tables],
        paper_ids=paper_ids,
        experiment_info_ids=experiment_ids,
        variable_mappings=mappings,
        comparability_status=outcome.status,
        method="逐项核对变量含义、单位、实验条件、测量方法和样本范围；未执行未经确认的换算",
        summary=outcome.summary,
        metrics=_metrics(outcome.checks),
        charts=[],
        limitations=limitations,
        warnings=warnings,
        evidence_ids=evidence_ids,
        comparability_checks=[check.to_dict() for check in outcome.checks],
        processing_status=(
            ProcessingStatus.PARTIAL.value if warnings else ProcessingStatus.COMPLETED.value
        ),
    )
    if persist and store is not None:
        store.add(result)

    data = {
        "analysis": result.to_dict(),
        "analysis_id": result.id,
        "comparability_status": outcome.status,
        "comparability_checks": [check.to_dict() for check in outcome.checks],
        "differences": [
            {
                "dimension": check.dimension,
                "item_label": check.item_label,
                "status": check.status,
                "headline": check.display_headline,
                "impact": check.impact,
                "action": check.action,
            }
            for check in outcome.checks
            if check.status != "match"
        ],
        "notes": list(outcome.notes),
        "inputs": {
            "dataset_ids": [table.dataset.id for table in tables],
            "paper_ids": paper_ids,
            "experiment_info_ids": experiment_ids,
            "data_summaries": [
                {
                    "dataset_id": mapping.dataset_id,
                    "column_name": mapping.column_name,
                    **_summary_public(
                        _dataset_value_summary(
                            _table_for(tables, mapping.dataset_id),
                            find_column(
                                _table_for(tables, mapping.dataset_id).dataset,
                                mapping.column_name,
                            ),
                            analyses,
                            context.box_id,
                        )
                    ),
                }
                for mapping in mappings
            ],
        },
        "computed_by": "labbox.tasks.comparability",
    }
    return TaskResult.ok(
        task_type="data_analysis",
        box_id=context.box_id,
        status=(
            ProcessingStatus.PARTIAL if warnings else ProcessingStatus.COMPLETED
        ),
        data=data,
        answer=outcome.summary,
        warnings=warnings,
        citations=broker.citations(),
        request_id=request.request_id,
    )


def build_comparability(
    *,
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    records: Sequence[ExperimentInfo],
    context: BoxContext,
    broker: EvidenceBroker,
    analyses: AnalysisStore | None = None,
    data_context: dict[str, Any] | None = None,
    conversions: Sequence[dict[str, Any]] = (),
) -> ComparabilityOutcome:
    """Build the five-dimension audit without touching the store."""

    data_context = data_context or {}
    warnings: list[str] = []
    notes: list[str] = []
    checks: list[ComparisonCheck] = []
    comparison_quantities = _comparison_quantities(mappings, data_context)
    if comparison_quantities:
        notes.append(
            "本次比较的自变量（"
            + "、".join(_quantity_label(name) for name in sorted(comparison_quantities))
            + "）按比较维度处理，未计入混杂实验条件。"
        )
    group_columns = [item.column_name for item in mappings if item.role == "group"]
    if group_columns:
        notes.append(
            "分组列（" + "、".join(dict.fromkeys(group_columns)) + "）按比较维度处理，"
            "不要求论文侧存在同名变量。"
        )

    usable_records = [record for record in records if not record.is_empty()]
    if not usable_records:
        return ComparabilityOutcome(
            checks=[],
            status="needs_confirmation",
            summary="没有可用的实验信息记录，无法完成逐项核对。",
            limitations=["论文侧没有可读取的实验信息记录。"],
            notes=notes,
            warnings=warnings + ["论文侧没有可用的实验信息记录，未生成核对项。"],
        )

    mapped_columns = {(item.dataset_id, item.column_name) for item in mappings}
    by_dataset: dict[str, list[VariableMapping]] = {}
    for mapping in mappings:
        by_dataset.setdefault(mapping.dataset_id, []).append(mapping)

    for record in usable_records:
        for dataset_id, dataset_mappings in by_dataset.items():
            table = _table_for(tables, dataset_id)
            # Conditions, method and sample scope are properties of the
            # dataset+record pair, not of each column. Emitting them once per pair
            # keeps a 28-row duplicate table out of the UI.
            primary = next(
                (item for item in dataset_mappings if item.role in ("value", "y")),
                dataset_mappings[0],
            )
            primary_column = find_column(table.dataset, primary.column_name)
            if primary_column is None:  # pragma: no cover - guarded by the caller
                continue
            primary_summary = _dataset_value_summary(
                table, primary_column, analyses, context.box_id
            )
            primary_entry, _category, primary_path = _find_paper_entry(
                record, primary, primary_column
            )

            for mapping in dataset_mappings:
                if mapping.role == "group":
                    # The grouping column is the comparison dimension, not a
                    # quantity to find in the paper; conditions are still checked.
                    continue
                column = find_column(table.dataset, mapping.column_name)
                if column is None:  # pragma: no cover - guarded by the caller
                    continue
                summary = _dataset_value_summary(table, column, analyses, context.box_id)
                entry, category, path = _find_paper_entry(record, mapping, column)
                right_evidence = _valid_evidence(
                    entry.evidence_ids if entry else [], broker, warnings
                )
                checks.append(
                    _variable_meaning_check(
                        mapping=mapping,
                        column=column,
                        summary=summary,
                        table=table,
                        record=record,
                        entry=entry,
                        category=category,
                        path=path,
                        evidence_ids=right_evidence,
                    )
                )
                unit_check, _converted = _unit_check(
                    mapping=mapping,
                    column=column,
                    table=table,
                    record=record,
                    entry=entry,
                    path=path,
                    evidence_ids=right_evidence,
                    conversions=conversions,
                    context=context,
                )
                checks.append(unit_check)

            # Each shared check cites the fragments that actually state *that*
            # fact: method rows cite methods, sample type cites research_object,
            # and so on. Reusing the y-value citation everywhere would make a
            # method claim point at the wrong sentence.
            object_evidence = _valid_evidence(
                record.field_evidence.get("research_object", []), broker, warnings
            )
            material_evidence = _valid_evidence(
                [
                    evidence_id
                    for entry in record.materials
                    for evidence_id in entry.evidence_ids
                ],
                broker,
                warnings,
            )
            method_evidence = _valid_evidence(
                [
                    evidence_id
                    for entry in record.methods
                    for evidence_id in entry.evidence_ids
                ],
                broker,
                warnings,
            )
            sample_size_evidence = _valid_evidence(
                [
                    evidence_id
                    for entry in record.conditions
                    if _entry_quantity(entry) in ("sample_size", "replicates")
                    for evidence_id in entry.evidence_ids
                ],
                broker,
                warnings,
            )
            range_entry = primary_entry
            range_path = primary_path
            range_column = primary_column
            range_summary = primary_summary
            x_mapping = next(
                (item for item in dataset_mappings if item.role == "x"), None
            )
            if x_mapping is not None:
                x_column = find_column(table.dataset, x_mapping.column_name)
                if x_column is not None:
                    range_column = x_column
                    range_summary = _dataset_value_summary(
                        table, x_column, analyses, context.box_id
                    )
                    found, _cat, found_path = _find_paper_entry(
                        record, x_mapping, x_column
                    )
                    if found is not None:
                        range_entry = found
                        range_path = found_path
            range_evidence = _valid_evidence(
                range_entry.evidence_ids if range_entry else [], broker, warnings
            )

            condition_checks = _condition_checks(
                mapping=primary,
                table=table,
                record=record,
                data_context=data_context,
                comparison_quantities=comparison_quantities,
                mapped_columns=mapped_columns,
                conversions=conversions,
                context=context,
                broker=broker,
                warnings=warnings,
            )
            if not condition_checks:
                condition_checks = [
                    _missing_conditions_check(table=table, record=record)
                ]
            checks.extend(condition_checks)
            checks.append(
                _method_check(
                    mapping=primary,
                    table=table,
                    record=record,
                    data_context=data_context,
                    evidence_ids=method_evidence,
                )
            )
            checks.extend(
                _sample_scope_checks(
                    mapping=primary,
                    table=table,
                    column=primary_column,
                    summary=primary_summary,
                    record=record,
                    entry=range_entry,
                    path=range_path,
                    data_context=data_context,
                    object_evidence=object_evidence,
                    material_evidence=material_evidence,
                    sample_size_evidence=sample_size_evidence,
                    range_evidence=range_evidence,
                    range_column=range_column,
                    range_summary=range_summary,
                    conversions=conversions,
                    context=context,
                )
            )

    status = _overall_status(checks)
    summary = _summary_text(checks, status)
    limitations = _limitations(checks, data_context)
    return ComparabilityOutcome(
        checks=checks,
        status=status,
        summary=summary,
        limitations=limitations,
        notes=notes,
        warnings=warnings,
    )


# --- paper records -----------------------------------------------------------


def _paper_records(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any,
    persist: bool,
) -> tuple[list[ExperimentInfo], list[str], TaskResult | None]:
    warnings: list[str] = []
    records: list[ExperimentInfo] = []

    if request.experiment_info_ids:
        if experiments is None:
            return [], [], _refused(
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
                # Same wording for "another box" and "does not exist": an id must
                # not reveal what another box holds.
                return [], [], _refused(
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
        return records, warnings, None

    if not request.paper_ids:
        return [], [], _refused(
            request,
            context,
            TASK_INPUT_REQUIRED,
            [
                NeedsInput(
                    field="paper_ids",
                    prompt="要与哪一篇论文的实验条件核对？",
                    reason="请求未指定论文",
                    task_type="data_analysis",
                    options=[
                        {"kind": "paper", "paper_id": item.id, "label": item.title or item.id}
                        for item in broker.papers.papers(context.box_id)
                    ],
                )
            ],
        )

    for paper_id in request.paper_ids:
        try:
            paper = broker.require_paper(paper_id)
        except TaskError as exc:
            # Another box's id and a nonexistent id get the same refusal; the
            # handler must not let the citation gate's exception escape.
            return [], warnings, _refused(
                request,
                context,
                exc.code,
                [
                    NeedsInput(
                        field="paper_ids",
                        prompt="请求的论文不在当前课题盒子中，请重新选择。",
                        reason="论文不属于该盒子或尚未导入",
                        task_type="data_analysis",
                    )
                ],
                details={"paper_id": paper_id, "box_id": context.box_id},
                message="请求的论文不在当前课题盒子中，核对未执行。",
            )
        title = paper.title or paper_id
        stored = (
            list(experiments.list(context.box_id, paper_id=paper_id))
            if experiments is not None
            else []
        )
        cards = stored
        if not cards:
            run = extract_from_store(broker.papers, box_id=context.box_id, paper_id=paper_id)
            if run.failed:
                warnings.append(
                    f"《{title}》无法读取实验信息：{run.error.message if run.error else '提取未完成'}"
                )
                continue
            cards = run.records
            if persist and experiments is not None:
                for card in cards:
                    experiments.add(card)
        usable = [card for card in cards if not card.is_empty()]
        if not usable:
            warnings.append(f"《{title}》没有可用的实验信息记录，未参与核对。")
            continue
        records.extend(usable)

    if not records:
        return [], warnings, _refused(
            request,
            context,
            TASK_NO_EVIDENCE,
            [
                NeedsInput(
                    field="paper_ids",
                    prompt="所请求的论文没有可读取的实验条件或变量，无法核对。",
                    reason="论文侧没有可用记录",
                    task_type="data_analysis",
                )
            ],
            details={"paper_ids": list(request.paper_ids)},
        )
    return records, warnings, None


# --- dimension: variable meaning --------------------------------------------


def _variable_meaning_check(
    *,
    mapping: VariableMapping,
    column: dict[str, Any],
    summary: dict[str, Any],
    table: DatasetTable,
    record: ExperimentInfo,
    entry: StructuredValue | None,
    category: str | None,
    path: str | None,
    evidence_ids: list[str],
) -> ComparisonCheck:
    item = _quantity(column, mapping) or _normalize_key(mapping.standard_name or mapping.column_name)
    item_label = label_for(item) if item else str(mapping.standard_name or mapping.column_name)
    left = _dataset_side(
        table=table,
        column=column,
        value=_dataset_value_text(summary, column_unit(column)),
        unit=column_unit(column),
        summary=summary,
        field=str(column.get("name")),
        extra={"standard_name": mapping.standard_name, "review_status": mapping.review_status},
    )
    right = _paper_side(
        record=record,
        entry=entry,
        path=path,
        category=category,
        evidence_ids=evidence_ids,
    )
    difference = ""
    impact = ""
    action = "proceed"
    status = "match"

    if entry is None:
        status, action = "not_reported", "confirm_mapping"
        difference = "论文侧没有与该映射对应的变量或测量项。"
        impact = "无法确认两侧测量的是同一个对象，当前不能合并为同一变量。"
    else:
        left_q = _quantity(column, mapping)
        right_q = _entry_quantity(entry)
        left_type = str(column.get("data_type") or "")
        right_numeric = _entry_numbers(entry) or bool(entry.unit)
        if not mapping.confirmed:
            status, action = "needs_confirmation", "confirm_mapping"
            difference = (
                f"列「{column.get('name')}」到「{entry.name}」的映射尚未经用户确认"
                "（review_status=pending/needs_review）。同名或名称相近不能代替确认。"
            )
            impact = "映射未确认时，变量含义是否相同仍待核实。"
        elif left_q and right_q and left_q != right_q:
            # A user-confirmed mapping cannot make two named quantities into one
            # measurement object: "吸附量" and "去除率" stay different even when
            # the user clicked the wrong paper variable.
            status, action = "mismatch", "stop"
            difference = (
                f"数据列指向「{_quantity_label(left_q)}」，论文变量指向"
                f"「{_quantity_label(right_q)}」，两者不是同一测量对象。"
            )
            impact = "测量对象不同，不能合并比较或拟合。"
        elif left_type not in ("number", "mixed") and right_numeric:
            status, action = "mismatch", "stop"
            difference = (
                f"数据列类型为 {left_type}，论文侧报告的是数值量"
                f"（{entry.raw_value or entry.name}），二者不能按同一变量比较。"
            )
            impact = "数据类型不兼容，无法做数值比较。"
        elif _explicit_paper_name(mapping, entry) or _names_match(mapping, entry):
            status = "match"
            difference = (
                f"数据列「{column.get('name')}」与论文「{entry.name}」均表示"
                f"{item_label}，且映射已确认。"
            )
            impact = "变量含义一致，可继续核对单位与条件。"
        else:
            status, action = "needs_confirmation", "confirm_mapping"
            difference = (
                f"列名「{column.get('name')}」与论文变量「{entry.name}」"
                "没有可核对的同名或别名依据。"
            )
            impact = "名称不足以证明测量对象相同，需用户确认映射。"

    headline = (
        f"{item_label}：变量含义一致"
        if status == "match"
        else f"{item_label}：变量含义{STATUS_LABELS[status]}"
    )
    return ComparisonCheck(
        dimension="variable_meaning",
        item=item or str(mapping.standard_name or mapping.column_name),
        item_label=item_label,
        status=status,
        left=left,
        right=right,
        difference=difference,
        impact=impact,
        action=action,
        display_headline=headline,
        evidence_ids=list(evidence_ids),
    )


# --- dimension: unit ---------------------------------------------------------


def _unit_check(
    *,
    mapping: VariableMapping,
    column: dict[str, Any],
    table: DatasetTable,
    record: ExperimentInfo,
    entry: StructuredValue | None,
    path: str | None,
    evidence_ids: list[str],
    conversions: Sequence[dict[str, Any]],
    context: BoxContext,
) -> tuple[ComparisonCheck, dict[str, Any] | None]:
    item = _quantity(column, mapping) or _normalize_key(mapping.standard_name or mapping.column_name)
    item_label = label_for(item) if item else str(mapping.standard_name or mapping.column_name)
    left_unit = column_unit(column)
    right_unit = entry.unit if entry else None
    left = _dataset_side(
        table=table,
        column=column,
        value=str(column.get("name")),
        unit=left_unit,
        field=str(column.get("name")),
        extra={"unit_source": "CSV 列名/用户确认"},
    )
    right = _paper_side(
        record=record,
        entry=entry,
        path=path,
        category="unit",
        evidence_ids=evidence_ids,
    )
    conversion = None
    status = "match"
    difference = ""
    impact = ""
    action = "proceed"

    if entry is None:
        status, action = "not_reported", "confirm_mapping"
        difference = "论文侧未找到对应变量，单位无从核对。"
        impact = "缺少论文侧单位，不能确认数值可直接比较。"
    elif not left_unit and not right_unit:
        status, action = "not_reported", "confirm_mapping"
        difference = "两侧都没有记录单位。"
        impact = "没有单位就无法确认数量级和换算关系，不能按数值合并。"
    elif not left_unit or not right_unit:
        missing_side = "数据列" if not left_unit else "论文变量"
        status, action = "not_reported", "confirm_mapping"
        difference = f"{missing_side}未报告单位（数据侧 {left_unit or '未报告'}，论文侧 {right_unit or '未报告'}）。"
        impact = "单侧缺单位时无法核对量级，不能按数值合并。"
    elif same_unit(left_unit, right_unit):
        left_known = is_known(left_unit)
        right_known = is_known(right_unit)
        if left_known and right_known:
            difference = f"两侧单位一致（{normalize_unit(left_unit) or left_unit}）。"
            impact = "单位一致，无需换算。"
        else:
            status, action = "needs_confirmation", "confirm_mapping"
            difference = (
                f"两侧文字相同但单位「{left_unit}」不在受控换算表内，语义无法确认。"
            )
            impact = "未知单位可能不是同一量纲，不能直接比较。"
    else:
        left_numbers, _notes = numeric_column(table, column)
        decision = _conversion_decision(
            left_unit=left_unit,
            right_unit=right_unit,
            conversions=conversions,
            mapping=mapping,
            record=record,
            context=context,
            raw_values=left_numbers,
            target_values=_entry_numbers(entry),
            raw_source_field=f"dataset:{column.get('name')}",
            target_source_field=f"paper:{record.id}:{path}",
        )
        conversion = decision["conversion"]
        if decision["rule"] is None:
            status, action = "mismatch", "separate_analysis"
            difference = (
                f"数据侧单位 {left_unit} 与论文侧 {right_unit} 之间没有受控换算规则"
                f"（量纲族：{unit_family(left_unit) or '未知'} / "
                f"{unit_family(right_unit) or '未知'}）。"
            )
            impact = "单位不可换算，数值不能合并比较或拟合。"
        elif decision["applied"]:
            status = "match"
            difference = (
                f"单位不同（{left_unit} → {right_unit}），已按用户确认的规则换算："
                f"{decision['conversion']['formula']}。"
            )
            impact = "换算已确认并执行，可按目标单位比较。"
        else:
            status, action = "conversion_required", "confirm_conversion"
            difference = (
                f"单位不同（{left_unit} vs {right_unit}），存在受控换算规则："
                f"{decision['rule'].formula}。本次尚未执行。"
            )
            impact = "只有用户确认并执行换算后，数值才可合并；当前不能判为可比。"

    headline = {
        "match": f"{item_label}：单位一致" if status == "match" and (same_unit(left_unit, right_unit)) else f"{item_label}：单位已按规则换算",
        "conversion_required": f"{item_label}：单位不同，可按指定规则转换",
        "not_reported": f"{item_label}：论文未报告单位，无法确认一致",
        "mismatch": f"{item_label}：单位不兼容",
        "needs_confirmation": f"{item_label}：单位语义待确认",
    }.get(status, f"{item_label}：单位{STATUS_LABELS[status]}")
    return (
        ComparisonCheck(
            dimension="unit",
            item=item or str(mapping.standard_name or mapping.column_name),
            item_label=item_label,
            status=status,
            left=left,
            right=right,
            difference=difference,
            impact=impact,
            action=action,
            display_headline=headline,
            conversion=conversion,
            evidence_ids=list(evidence_ids),
        ),
        conversion,
    )


# --- dimension: experimental conditions -------------------------------------


def _missing_conditions_check(
    *, table: DatasetTable, record: ExperimentInfo
) -> ComparisonCheck:
    return ComparisonCheck(
        dimension="experimental_conditions",
        item="conditions",
        item_label="实验条件",
        status="not_reported",
        left={
            "side": "dataset",
            "source_type": "dataset",
            "dataset_id": table.dataset.id,
            "field": "conditions",
            "value": None,
            "unit": None,
            "status": "not_reported",
            "evidence_ids": [],
        },
        right={
            "side": "paper",
            "source_type": "experiment_info",
            "paper_id": record.paper_id,
            "experiment_info_id": record.id,
            "field": "conditions",
            "value": None,
            "unit": None,
            "status": "not_reported",
            "evidence_ids": [],
        },
        difference="数据侧与论文侧都没有报告可核对的实验条件。",
        impact="没有条件信息时无法确认是否在同一条件下比较，不把空白视为一致。",
        action="provide_information",
        display_headline="实验条件未报告，无法确认一致",
        blocking=True,
        evidence_ids=[],
    )


def _condition_checks(
    *,
    mapping: VariableMapping,
    table: DatasetTable,
    record: ExperimentInfo,
    data_context: dict[str, Any],
    comparison_quantities: set[str],
    mapped_columns: set[tuple[str, str]],
    conversions: Sequence[dict[str, Any]],
    context: BoxContext,
    broker: EvidenceBroker,
    warnings: list[str],
) -> list[ComparisonCheck]:
    data_conditions = _data_conditions(
        table, data_context, comparison_quantities, mapped_columns
    )
    paper_conditions = _paper_conditions(record, comparison_quantities)
    checks: list[ComparisonCheck] = []
    for name in sorted(set(data_conditions) | set(paper_conditions)):
        if name in comparison_quantities:
            continue
        left = data_conditions.get(name)
        right = paper_conditions.get(name)
        evidence_ids = _valid_evidence(
            [evidence_id for item in right or [] for evidence_id in item.evidence_ids],
            broker,
            warnings,
        )
        checks.append(
            _one_condition_check(
                name=name,
                left=left,
                right=right,
                mapping=mapping,
                record=record,
                conversions=conversions,
                context=context,
                evidence_ids=evidence_ids,
            )
        )
    return checks


def _one_condition_check(
    *,
    name: str,
    left: dict[str, Any] | None,
    right: list[StructuredValue] | None,
    mapping: VariableMapping,
    record: ExperimentInfo,
    conversions: Sequence[dict[str, Any]],
    context: BoxContext,
    evidence_ids: list[str],
) -> ComparisonCheck:
    item_label = label_for(name) if name else "条件"
    left_payload = (
        dict(left["source"])
        if left
        else {
            "side": "dataset",
            "source_type": "dataset",
            "dataset_id": mapping.dataset_id,
            "field": name,
            "value": None,
            "unit": None,
            "status": "not_reported",
            "evidence_ids": [],
        }
    )
    right_payload = (
        _paper_condition_side(record, name, right, evidence_ids)
        if right
        else {
            "side": "paper",
            "source_type": "experiment_info",
            "paper_id": record.paper_id,
            "experiment_info_id": record.id,
            "field": name,
            "value": None,
            "unit": None,
            "status": "not_reported",
            "evidence_ids": [],
        }
    )
    status = "match"
    difference = ""
    impact = ""
    action = "proceed"
    conversion = None
    left_values = list(left["values"]) if left else []
    right_values = _condition_values(right or [])
    left_unit = left["unit"] if left else None
    right_unit = (right[0].unit if right and right[0].unit else None)
    right_unit = right_unit or next(
        (entry.normalized_unit for entry in right or [] if entry.normalized_unit), None
    )

    if not left:
        status, action = "not_reported", "provide_information"
        difference = f"数据侧未记录{item_label}。"
        impact = "论文报告了该条件而数据侧没有，无法确认是否在同一条件下比较。"
    elif not right:
        status, action = "not_reported", "provide_information"
        difference = f"论文未报告{item_label}，无法确认该条件一致。"
        impact = "未报告的条件不视为相同条件，当前不能确认可合并比较。"
    elif not left_values or not right_values:
        left_text = left.get("value") or MISSING_VALUE
        right_text = (right[0].raw_value if right else None) or MISSING_VALUE
        if _texts_match(str(left_text), str(right_text)):
            difference = f"两侧{item_label}的定性表述一致（{left_text}）。"
            impact = "定性条件一致，可继续核对其他维度。"
        else:
            status, action = "mismatch", "separate_analysis"
            difference = f"两侧{item_label}表述不同（数据侧 {left_text}，论文侧 {right_text}）。"
            impact = "定性条件不一致，不能合并为同一条件。"
    elif name not in UNITLESS_CONDITIONS and (not left_unit or not right_unit):
        status, action = "not_reported", "provide_information"
        difference = (
            f"{item_label}缺少单位（数据侧 {left_unit or '未报告'}，"
            f"论文侧 {right_unit or '未报告'}），不能确认数值处于同一尺度。"
        )
        impact = "缺单位时无法确认条件值是否相同，不按数值判为一致。"
    else:
        decision = _conversion_decision(
            left_unit=left_unit,
            right_unit=right_unit,
            conversions=conversions,
            mapping=mapping,
            record=record,
            context=context,
            raw_values=[
                float(value)
                for value in left_values
                if _as_number(value) is not None
            ],
            target_values=[
                float(value)
                for value in right_values
                if _as_number(value) is not None
            ],
            raw_source_field=str((left or {}).get("source", {}).get("field") or name),
            target_source_field=f"conditions.{name}",
        )
        conversion = decision["conversion"]
        converted_right = right_values
        converted_left = left_values
        if left_unit and right_unit and not same_unit(left_unit, right_unit):
            if decision["rule"] is None:
                status, action = "mismatch", "separate_analysis"
                difference = (
                    f"{item_label}的单位无法换算（{left_unit} vs {right_unit}），"
                    "不能按同一条件比较。"
                )
                impact = "单位不兼容，条件值不能对齐。"
            elif decision["applied"] and decision["direction"] == "left_to_right":
                converted_left = convert_values(left_values, decision["rule"])
                difference = (
                    f"{item_label}单位不同（{left_unit} → {right_unit}），已按"
                    f"{decision['rule'].formula}换算后比较。"
                )
            elif decision["applied"] and decision["direction"] == "right_to_left":
                converted_right = convert_values(right_values, decision["rule"])
                difference = (
                    f"{item_label}单位不同（{right_unit} → {left_unit}），已按"
                    f"{decision['rule'].formula}换算后比较。"
                )
            else:
                status, action = "conversion_required", "confirm_conversion"
                difference = (
                    f"{item_label}单位不同（{left_unit} vs {right_unit}），"
                    f"可按 {decision['rule'].formula} 换算，但本次尚未执行。"
                )
                impact = "换算未确认，条件是否一致仍待确认。"
        if status == "match":
            common = _common_values(converted_left, converted_right)
            left_display_unit = (
                right_unit
                if decision.get("applied") and decision["direction"] == "left_to_right"
                else left_unit
            )
            right_display_unit = (
                left_unit
                if decision.get("applied") and decision["direction"] == "right_to_left"
                else right_unit
            )
            if common:
                if len(converted_left) > 1 or len(converted_right) > 1:
                    status, action = "needs_confirmation", "group_by_condition"
                    difference = (
                        (difference + " " if difference else "")
                        + f"{item_label}存在多个取值（数据侧 {_values_text(converted_left, left_display_unit)}；"
                        f"论文侧 {_values_text(converted_right, right_display_unit)}），"
                        "只能按条件分组比较。"
                    )
                    impact = "多条件值不能合并成一个条件，需分组或分别呈现。"
                else:
                    difference = (
                        difference
                        or f"{item_label}一致（{_values_text(converted_left, left_display_unit)}）。"
                    )
                    impact = "条件一致，可继续核对其他维度。"
            else:
                status, action = "mismatch", "separate_analysis"
                difference = (
                    f"{item_label}不一致（数据侧 {_values_text(converted_left, left_display_unit)}；"
                    f"论文侧 {_values_text(converted_right, right_display_unit)}）。"
                )
                impact = "关键实验条件冲突，当前不能合并比较或拟合。"

    headline = {
        "match": f"{item_label}一致",
        "conversion_required": f"{item_label}单位不同，可按指定规则转换",
        "needs_confirmation": f"{item_label}需按条件分组",
        "mismatch": f"{item_label}不一致",
        "not_reported": f"论文未报告{item_label}，无法确认该条件一致"
        if not right
        else f"数据侧未记录{item_label}",
    }.get(status, f"{item_label}{STATUS_LABELS[status]}")
    return ComparisonCheck(
        dimension="experimental_conditions",
        item=name,
        item_label=item_label,
        status=status,
        left=left_payload,
        right=right_payload,
        difference=difference,
        impact=impact,
        action=action,
        display_headline=headline,
        conversion=conversion,
        evidence_ids=list(evidence_ids),
    )


# --- dimension: measurement method ------------------------------------------


def _method_check(
    *,
    mapping: VariableMapping,
    table: DatasetTable,
    record: ExperimentInfo,
    data_context: dict[str, Any],
    evidence_ids: list[str],
) -> ComparisonCheck:
    left_methods = _data_methods(data_context)
    right_methods = list(
        dict.fromkeys(
            entry.raw_value or entry.name
            for entry in record.methods
            if entry.raw_value or entry.name
        )
    )
    left = {
        "side": "dataset",
        "source_type": "data_context",
        "dataset_id": table.dataset.id,
        "field": "method",
        "value": "；".join(left_methods) if left_methods else None,
        "unit": None,
        "status": "reported" if left_methods else "not_reported",
        "evidence_ids": [],
    }
    right = {
        "side": "paper",
        "source_type": "experiment_info",
        "paper_id": record.paper_id,
        "experiment_info_id": record.id,
        "field": "methods",
        "value": "；".join(right_methods) if right_methods else None,
        "unit": None,
        "status": "reported" if right_methods else "not_reported",
        "evidence_ids": list(evidence_ids),
    }
    status = "match"
    action = "proceed"
    if not left_methods and not right_methods:
        status, action = "not_reported", "provide_information"
        difference = "数据侧与论文侧都没有可核对的测量方法描述。"
        impact = "方法未知，不能确认结果是否可直接比较。"
    elif not left_methods:
        status, action = "not_reported", "provide_information"
        difference = "数据侧未提供测量方法/仪器说明。"
        impact = "缺少数据侧方法信息，无法确认与论文方法一致。"
    elif not right_methods:
        status, action = "not_reported", "provide_information"
        difference = "论文未报告测量方法或仪器。"
        impact = "未报告的方法不视为相同，不能确认结果可直接比较。"
    elif _texts_overlap(left_methods, right_methods):
        difference = (
            "两侧均描述了测量方法，且有可核对的重合表述（"
            + _overlap_text(left_methods, right_methods)
            + "）。"
        )
        impact = "方法存在一致表述，可继续核对其他维度；未列出的细节仍需人工确认。"
    else:
        status, action = "mismatch", "stop"
        difference = (
            "两侧测量方法/仪器没有可核对的重合表述（数据侧："
            + "；".join(left_methods)
            + "；论文侧："
            + "；".join(right_methods)
            + "）。"
        )
        impact = "测量协议不同，结果不能直接合并比较。"
    headline = {
        "match": "测量方法有可核对的一致表述",
        "mismatch": "测量方法不一致",
        "not_reported": "测量方法未报告，无法确认一致",
    }.get(status, f"测量方法{STATUS_LABELS[status]}")
    return ComparisonCheck(
        dimension="measurement_method",
        item="method",
        item_label="测量方法",
        status=status,
        left=left,
        right=right,
        difference=difference,
        impact=impact,
        action=action,
        display_headline=headline,
        evidence_ids=list(evidence_ids),
    )


# --- dimension: sample scope -------------------------------------------------


def _sample_scope_checks(
    *,
    mapping: VariableMapping,
    table: DatasetTable,
    column: dict[str, Any],
    summary: dict[str, Any],
    record: ExperimentInfo,
    entry: StructuredValue | None,
    path: str | None,
    data_context: dict[str, Any],
    object_evidence: list[str],
    material_evidence: list[str],
    sample_size_evidence: list[str],
    range_evidence: list[str],
    range_column: dict[str, Any],
    range_summary: dict[str, Any],
    conversions: Sequence[dict[str, Any]],
    context: BoxContext,
) -> list[ComparisonCheck]:
    sample = data_context.get("sample") or {}
    checks: list[ComparisonCheck] = []

    # sample type
    left_type = sample.get("sample_type") or data_context.get("sample_type")
    right_type = record.research_object
    checks.append(
        _scope_check(
            item="sample_type",
            item_label="样品类型",
            left_value=left_type,
            left_unit=None,
            left_source={
                "side": "dataset",
                "source_type": "data_context",
                "dataset_id": table.dataset.id,
                "field": "sample.sample_type",
            },
            right_value=right_type,
            right_unit=None,
            right_source={
                "side": "paper",
                "source_type": "experiment_info",
                "paper_id": record.paper_id,
                "experiment_info_id": record.id,
                "field": "research_object",
                "evidence_ids": list(object_evidence),
            },
            evidence_ids=object_evidence,
            blocking=True,
        )
    )

    # sample source / pretreatment, only when the data side states them
    for key, item_label in (("source", "样品来源"), ("pretreatment", "样品处理方式")):
        left_value = sample.get(key)
        if not left_value:
            checks.append(
                _scope_check(
                    item=key,
                    item_label=item_label,
                    left_value=None,
                    left_unit=None,
                    left_source={
                        "side": "dataset",
                        "source_type": "data_context",
                        "dataset_id": table.dataset.id,
                        "field": f"sample.{key}",
                    },
                    right_value=_paper_materials_text(record),
                    right_unit=None,
                    right_source={
                        "side": "paper",
                        "source_type": "experiment_info",
                        "paper_id": record.paper_id,
                        "experiment_info_id": record.id,
                        "field": "materials",
                        "evidence_ids": list(material_evidence),
                    },
                    evidence_ids=material_evidence,
                    blocking=False,
                )
            )
            continue
        right_value = _paper_materials_text(record)
        checks.append(
            _scope_check(
                item=key,
                item_label=item_label,
                left_value=left_value,
                left_unit=None,
                left_source={
                    "side": "dataset",
                    "source_type": "data_context",
                    "dataset_id": table.dataset.id,
                    "field": f"sample.{key}",
                },
                right_value=right_value,
                right_unit=None,
                right_source={
                    "side": "paper",
                    "source_type": "experiment_info",
                    "paper_id": record.paper_id,
                    "experiment_info_id": record.id,
                    "field": "materials",
                    "evidence_ids": list(material_evidence),
                },
                evidence_ids=material_evidence,
                blocking=True,
                paper_missing_status="needs_confirmation",
            )
        )

    # sample size
    left_n = summary.get("n") or sample.get("n")
    right_n = _paper_sample_size(record)
    checks.append(
        _scope_check(
            item="sample_size",
            item_label="样本量",
            left_value=left_n,
            left_unit="条",
            left_source={
                "side": "dataset",
                "source_type": "dataset_summary",
                "dataset_id": table.dataset.id,
                "field": "data_summary.n",
                "summary_source": summary.get("summary_source"),
            },
            right_value=right_n,
            right_unit="条",
            right_source={
                "side": "paper",
                "source_type": "experiment_info",
                "paper_id": record.paper_id,
                "experiment_info_id": record.id,
                "field": "conditions.sample_size",
                "evidence_ids": list(sample_size_evidence),
            },
            evidence_ids=sample_size_evidence,
            blocking=False,
            numeric=True,
        )
    )

    # value range
    left_range = _dataset_value_range(table, range_column, range_summary)
    right_range = _paper_value_range(record, mapping, entry)
    if left_range and right_range:
        left_unit = column_unit(range_column)
        right_unit = entry.unit if entry else None
        conversion = None
        converted_left = left_range
        converted_right = right_range
        left_display_unit, right_display_unit = left_unit, right_unit
        if same_unit(left_unit, right_unit) or (not left_unit and not right_unit):
            overlap = not (
                converted_left[1] < converted_right[0]
                or converted_right[1] < converted_left[0]
            )
            status = "match" if overlap else "mismatch"
            action = "proceed" if overlap else "separate_analysis"
            difference = (
                f"两侧取值范围{'有重叠' if overlap else '没有重叠'}：数据侧 "
                f"{_range_text(converted_left)}，论文侧 {_range_text(converted_right)}。"
            )
            impact = (
                "取值范围存在重叠，可在共同区间内比较。"
                if overlap
                else "论文范围与数据范围不重叠，跨范围比较属于外推，当前不能合并拟合。"
            )
        elif not left_unit or not right_unit:
            status, action = "needs_confirmation", "confirm_mapping"
            difference = (
                f"取值范围单位不完整（数据侧 {left_unit or '未报告'}，"
                f"论文侧 {right_unit or '未报告'}），无法对齐区间。"
            )
            impact = "单位缺失时取值范围不能按同一尺度比较。"
        else:
            decision = _conversion_decision(
                left_unit=left_unit,
                right_unit=right_unit,
                conversions=conversions,
                mapping=mapping,
                record=record,
                context=context,
                raw_values=list(left_range),
                target_values=list(right_range),
                raw_source_field=f"dataset:{range_column.get('name')}",
                target_source_field=f"paper:{record.id}:{path or 'value_range'}",
            )
            conversion = decision["conversion"]
            if decision["rule"] is None:
                status, action = "mismatch", "separate_analysis"
                difference = (
                    f"取值范围单位无法换算（{left_unit} vs {right_unit}），"
                    "不能对齐区间。"
                )
                impact = "单位不兼容，取值范围不能比较。"
            elif not decision["applied"]:
                status, action = "conversion_required", "confirm_conversion"
                difference = (
                    f"取值范围单位不同（{left_unit} vs {right_unit}），"
                    f"可按 {decision['rule'].formula} 换算，但本次尚未执行。"
                )
                impact = "换算未确认，取值范围是否重叠仍待确认。"
            else:
                if decision["direction"] == "left_to_right":
                    converted_left = tuple(
                        convert_values(converted_left, decision["rule"])
                    )
                    left_display_unit = right_unit
                else:
                    converted_right = tuple(
                        convert_values(converted_right, decision["rule"])
                    )
                    right_display_unit = left_unit
                overlap = not (
                    converted_left[1] < converted_right[0]
                    or converted_right[1] < converted_left[0]
                )
                status = "match" if overlap else "mismatch"
                action = "proceed" if overlap else "separate_analysis"
                difference = (
                    f"已按 {decision['rule'].formula} 换算后比较取值范围："
                    f"两侧{'有重叠' if overlap else '没有重叠'}。"
                )
                impact = (
                    "换算已确认，取值范围可对齐。"
                    if overlap
                    else "换算后范围仍不重叠，跨范围比较属于外推。"
                )
        checks.append(
            ComparisonCheck(
                dimension="sample_scope",
                item="value_range",
                item_label="取值范围",
                status=status,
                left=_dataset_side(
                    table=table,
                    column=range_column,
                    value=_range_text(converted_left),
                    unit=left_display_unit,
                    summary=range_summary,
                    field=f"{range_column.get('name')} 取值范围",
                ),
                right=_paper_side(
                    record=record,
                    entry=entry,
                    path=path,
                    category="value_range",
                    value=_range_text(converted_right),
                    unit=right_display_unit,
                    evidence_ids=range_evidence,
                ),
                difference=difference,
                impact=impact,
                action=action,
                display_headline=(
                    "取值范围有重叠"
                    if status == "match"
                    else "取值范围需换算"
                    if status == "conversion_required"
                    else "取值范围不重叠"
                ),
                conversion=conversion,
                blocking=status in ("mismatch", "conversion_required"),
                evidence_ids=list(range_evidence),
            )
        )
    else:
        checks.append(
            _scope_check(
                item="value_range",
                item_label="取值范围",
                left_value=_range_text(left_range) if left_range else None,
                left_unit=None,
                left_source={
                    "side": "dataset",
                    "source_type": "dataset_summary",
                    "dataset_id": table.dataset.id,
                    "field": f"{range_column.get('name')} 取值范围",
                },
                right_value=_range_text(right_range) if right_range else None,
                right_unit=None,
                right_source={
                    "side": "paper",
                    "source_type": "experiment_info",
                    "paper_id": record.paper_id,
                    "experiment_info_id": record.id,
                    "field": path or "value_range",
                    "evidence_ids": list(range_evidence),
                },
                evidence_ids=range_evidence,
                blocking=False,
            )
        )
    return checks


def _scope_check(
    *,
    item: str,
    item_label: str,
    left_value: Any,
    left_unit: str | None,
    left_source: dict[str, Any],
    right_value: Any,
    right_unit: str | None,
    right_source: dict[str, Any],
    evidence_ids: list[str],
    blocking: bool,
    numeric: bool = False,
    paper_missing_status: str = "not_reported",
) -> ComparisonCheck:
    left = {
        **left_source,
        "value": left_value,
        "unit": left_unit,
        "status": "reported" if left_value not in (None, "") else "not_reported",
        "evidence_ids": list(left_source.get("evidence_ids", [])),
    }
    right = {
        **right_source,
        "value": right_value,
        "unit": right_unit,
        "status": "reported" if right_value not in (None, "") else "not_reported",
        "evidence_ids": list(right_source.get("evidence_ids", evidence_ids)),
    }
    status = "match"
    action = "proceed"
    difference = ""
    impact = ""
    if left_value in (None, "") and right_value in (None, ""):
        status, action = "not_reported", "provide_information"
        difference = f"两侧都没有记录{item_label}。"
        impact = "该项未核对，结果中不会把未知当作相同。"
    elif left_value in (None, ""):
        status, action = "not_reported", "provide_information"
        difference = f"数据侧未记录{item_label}（论文侧：{right_value}）。"
        impact = "缺少数据侧信息，无法确认样本范围兼容。"
    elif right_value in (None, ""):
        status, action = paper_missing_status, "provide_information"
        difference = f"论文未报告{item_label}，无法确认与数据侧一致。"
        impact = "未报告的条件不视为相同条件。"
    elif numeric and _as_number(left_value) is not None and _as_number(right_value) is not None:
        difference = f"两侧{item_label}分别为 {left_value} 与 {right_value}；样本量不同只影响统计功效。"
        impact = "样本量不必相同，但差异会影响检验功效。"
    elif numeric:
        status, action = "needs_confirmation", "confirm_mapping"
        difference = (
            f"两侧{item_label}中有一侧不是可解析的数字（数据侧 {left_value}，"
            f"论文侧 {right_value}）。"
        )
        impact = "无法逐值核对样本量，不把文字表述当作相同。"
    elif _texts_match(str(left_value), str(right_value)):
        difference = f"两侧{item_label}有可核对的一致表述（{left_value} / {right_value}）。"
        impact = "样本范围存在一致表述，可继续核对其他维度。"
    elif _text_similarity(str(left_value), str(right_value)) >= 0.4:
        status, action = "needs_confirmation", "confirm_mapping"
        difference = (
            f"两侧{item_label}表述相近但不完全相同（数据侧 {left_value}，论文侧 {right_value}），"
            "不能仅凭文字相似判定兼容。"
        )
        impact = "需用户确认二者是否为同一范围；当前不视为一致。"
    else:
        status, action = "mismatch", "separate_analysis"
        difference = f"两侧{item_label}不一致（数据侧 {left_value}，论文侧 {right_value}）。"
        impact = "样本范围不兼容，当前不能合并比较。"
    if not blocking and status in ("not_reported", "needs_confirmation"):
        impact = impact + "（该项不阻塞整体单位/条件可比性，但需在结果中注明。）"
    headline = {
        "match": f"{item_label}一致",
        "not_reported": f"{item_label}未报告",
        "needs_confirmation": f"{item_label}待确认",
        "mismatch": f"{item_label}不兼容",
    }.get(status, f"{item_label}{STATUS_LABELS[status]}")
    return ComparisonCheck(
        dimension="sample_scope",
        item=item,
        item_label=item_label,
        status=status,
        left=left,
        right=right,
        difference=difference,
        impact=impact,
        action=action,
        display_headline=headline,
        blocking=blocking,
        evidence_ids=list(evidence_ids),
    )


# --- data side ---------------------------------------------------------------


def _dataset_value_summary(
    table: DatasetTable,
    column: dict[str, Any] | None,
    analyses: AnalysisStore | None,
    box_id: str,
) -> dict[str, Any]:
    """Task 5.2's stored summary when present, else the same statistics computed now."""

    if column is None:
        return {"n": 0, "values": [], "summary_source": {"kind": "none"}}
    values, notes = numeric_column(table, column)
    stored = _stored_summary(analyses, box_id, table.dataset.id, column)
    if stored is not None:
        summary, analysis_id = stored
        return {
            **summary,
            "values": values,
            "summary_source": {
                "kind": "analysis_result",
                "analysis_id": analysis_id,
                "analysis_type": SUMMARY,
                "dataset_id": table.dataset.id,
            },
            "notes": notes,
        }
    from .datasets import summarize_numbers

    summary = summarize_numbers(values)
    return {
        **summary,
        "values": values,
        "summary_source": {
            "kind": "computed",
            "module": "labbox.tasks.statistics",
            "dataset_id": table.dataset.id,
        },
        "notes": notes,
    }


def _stored_summary(
    analyses: AnalysisStore | None,
    box_id: str,
    dataset_id: str,
    column: dict[str, Any],
) -> tuple[dict[str, Any], str] | None:
    if analyses is None:
        return None
    names = {
        _normalize_key(str(column.get("display_name") or "")),
        _normalize_key(str(column.get("name") or "")),
    }
    for result in reversed(analyses.list(box_id)):
        if result.analysis_type != SUMMARY or dataset_id not in result.dataset_ids:
            continue
        summary: dict[str, Any] = {}
        for metric in result.metrics:
            name = str(metric.get("name") or "")
            match = re.match(r"^(?P<prefix>.+)\.(n|mean|sd|min|max|median)$", name)
            if not match:
                continue
            if _normalize_key(match.group("prefix")) not in names:
                continue
            summary[match.group(2)] = metric.get("value")
        if "n" in summary:
            return summary, result.id
    return None


def _data_conditions(
    table: DatasetTable,
    data_context: dict[str, Any],
    comparison_quantities: set[str],
    mapped_columns: set[tuple[str, str]],
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for column in table.dataset.columns:
        if (table.dataset.id, str(column.get("name"))) in mapped_columns:
            # The x/y/group mappings are the comparison itself; they are never
            # re-read as confounding conditions.
            continue
        name = _quantity(column, None)
        if name in ("sample_size", "replicates"):
            continue
        if name is None:
            if str(column.get("role")) == "condition" and column.get("data_type") in (
                "number",
                "mixed",
            ):
                name = _normalize_key(str(column.get("display_name") or column.get("name")))
            else:
                continue
        if not name or name in comparison_quantities:
            continue
        values = _column_values(table, column)
        if not values:
            continue
        unit = column_unit(column)
        out[name] = {
            "source": _dataset_side(
                table=table,
                column=column,
                value=_values_text(values, unit) if _numbers(values) else "、".join(map(str, values)),
                unit=unit,
                field=str(column.get("name")),
            ),
            "values": values,
            "unit": unit,
        }

    for raw in data_context.get("conditions") or []:
        if not isinstance(raw, dict):
            continue
        name = _quantity_from_text(str(raw.get("name") or raw.get("field") or ""))
        if not name:
            name = _normalize_key(str(raw.get("name") or ""))
        if not name or name in comparison_quantities:
            continue
        if name in ("sample_size", "replicates"):
            continue
        values = _condition_values_from_context(raw)
        unit = raw.get("unit") or _unit_from_raw(str(raw.get("raw_value") or ""))
        out[name] = {
            "source": {
                "side": "dataset",
                "source_type": "data_context",
                "dataset_id": table.dataset.id,
                "field": str(raw.get("source") or raw.get("name") or name),
                "value": raw.get("raw_value") if raw.get("raw_value") is not None else (values or None),
                "unit": unit,
                "status": "reported",
            },
            "values": values,
            "unit": unit,
        }
    return out


def _paper_conditions(
    record: ExperimentInfo, comparison_quantities: set[str]
) -> dict[str, list[StructuredValue]]:
    out: dict[str, list[StructuredValue]] = {}
    for entry in record.conditions:
        name = _entry_quantity(entry) or _normalize_key(entry.name)
        if not name or name in comparison_quantities:
            continue
        if name in ("sample_size", "replicates"):
            # Reported under sample scope, not as a confounding condition.
            continue
        out.setdefault(name, []).append(entry)
    return out


def _data_methods(data_context: dict[str, Any]) -> list[str]:
    out: list[str] = []
    method = data_context.get("method")
    if isinstance(method, str) and method.strip():
        out.append(method.strip())
    for item in data_context.get("methods") or []:
        if isinstance(item, dict):
            value = item.get("raw_value") or item.get("name")
            if value:
                out.append(str(value))
        elif item:
            out.append(str(item))
    return list(dict.fromkeys(out))


def _paper_materials_text(record: ExperimentInfo) -> str | None:
    parts = [entry.raw_value or entry.name for entry in record.materials if entry.raw_value or entry.name]
    return "；".join(dict.fromkeys(parts)) if parts else None


def _paper_sample_size(record: ExperimentInfo) -> Any:
    for entry in record.conditions:
        if _entry_quantity(entry) in ("sample_size", "replicates"):
            numbers = _entry_numbers(entry)
            if numbers:
                return numbers[0]
            if entry.raw_value:
                return entry.raw_value
    return None


def _paper_value_range(
    record: ExperimentInfo, mapping: VariableMapping, entry: StructuredValue | None
) -> tuple[float, float] | None:
    # For the x mapping the comparison domain is the paper's independent-variable
    # range; for the y mapping it is the reported value itself.
    if mapping.role == "x":
        for candidate in record.conditions:
            if _entry_quantity(candidate) in ("initial_concentration", "concentration"):
                parsed = _entry_range(candidate)
                if parsed:
                    return parsed
    if entry is not None:
        return _entry_range(entry)
    return None


def _dataset_value_range(
    table: DatasetTable, column: dict[str, Any], summary: dict[str, Any]
) -> tuple[float, float] | None:
    values = [value for value in summary.get("values") or [] if isinstance(value, (int, float))]
    if len(values) >= 2:
        return (float(min(values)), float(max(values)))
    return None


# --- helpers -----------------------------------------------------------------


def _conversion_decision(
    *,
    left_unit: str | None,
    right_unit: str | None,
    conversions: Sequence[dict[str, Any]],
    mapping: VariableMapping,
    record: ExperimentInfo,
    context: BoxContext,
    raw_values: Sequence[float] | None = None,
    target_values: Sequence[float] | None = None,
    raw_source_field: str | None = None,
    target_source_field: str | None = None,
) -> dict[str, Any]:
    spec = _matching_conversion(
        conversions,
        left_unit=left_unit,
        right_unit=right_unit,
        mapping=mapping,
        record=record,
        box_id=context.box_id,
    )
    left_to_right = conversion_rule(left_unit, right_unit)
    right_to_left = conversion_rule(right_unit, left_unit)
    direction = "left_to_right"
    rule: ConversionRule | None = left_to_right
    if rule is None and right_to_left is not None and spec is None:
        # Either direction gives the same explicit relationship; convert the side
        # that keeps the paper's unit untouched when no spec chose a direction.
        rule = right_to_left
        direction = "right_to_left"
    if spec is not None:
        from_unit = spec.get("from_unit") or left_unit
        to_unit = spec.get("to_unit") or right_unit
        specified = conversion_rule(from_unit, to_unit)
        if specified is not None:
            rule = specified
            direction = (
                "left_to_right"
                if same_unit(from_unit, left_unit)
                else "right_to_left"
                if same_unit(from_unit, right_unit)
                else "left_to_right"
            )
        else:
            rule = None
    confirmed = spec is not None and spec.get("confirmed") is True
    applied = bool(confirmed and rule is not None)
    conversion = None
    if rule is not None:
        if direction == "left_to_right":
            raw_side = _unique_numbers(raw_values) if raw_values is not None else None
            raw_unit, target_unit = left_unit, right_unit
            raw_field, target_field = raw_source_field, target_source_field
        else:
            raw_side = (
                _unique_numbers(target_values) if target_values is not None else None
            )
            raw_unit, target_unit = right_unit, left_unit
            raw_field, target_field = target_source_field, raw_source_field
        conversion = {
            **rule.to_dict(),
            "direction": direction,
            "applied": applied,
            "confirmed": confirmed,
            "raw_values": raw_side,
            "raw_value": _values_text(raw_side, raw_unit) if raw_side else None,
            "raw_unit": raw_unit,
            "raw_source_field": raw_field,
            "target_values": (
                _unique_numbers(target_values)
                if direction == "left_to_right" and target_values is not None
                else _unique_numbers(raw_values)
                if direction == "right_to_left" and raw_values is not None
                else None
            ),
            "target_unit": target_unit,
            "target_source_field": target_field,
            "converted_values": (
                convert_values(raw_side, rule) if applied and raw_side else None
            ),
            "converted_value": (
                _values_text(convert_values(raw_side, rule), target_unit)
                if applied and raw_side
                else None
            ),
            "source_field": {"raw": raw_field, "target": target_field},
            "note": (
                "用户已确认换算规则并执行。"
                if applied
                else "存在受控换算规则，但本次未获得确认，未把换算值用于结论。"
            ),
        }
    return {"rule": rule, "direction": direction, "applied": applied, "conversion": conversion}


def _matching_conversion(
    conversions: Sequence[dict[str, Any]],
    *,
    left_unit: str | None,
    right_unit: str | None,
    mapping: VariableMapping,
    record: ExperimentInfo,
    box_id: str,
) -> dict[str, Any] | None:
    for raw in conversions:
        if not isinstance(raw, dict):
            continue
        if raw.get("dataset_id") and raw.get("dataset_id") != mapping.dataset_id:
            continue
        if raw.get("column_name") and _normalize_key(
            str(raw.get("column_name"))
        ) != _normalize_key(mapping.column_name):
            continue
        if raw.get("paper_id") and raw.get("paper_id") != record.paper_id:
            continue
        if raw.get("experiment_info_id") and raw.get("experiment_info_id") != record.id:
            continue
        from_unit = raw.get("from_unit")
        to_unit = raw.get("to_unit")
        if from_unit and to_unit:
            if (same_unit(from_unit, left_unit) and same_unit(to_unit, right_unit)) or (
                same_unit(from_unit, right_unit) and same_unit(to_unit, left_unit)
            ):
                return raw
        else:
            return raw
    return None


def _find_paper_entry(
    record: ExperimentInfo, mapping: VariableMapping, column: dict[str, Any]
) -> tuple[StructuredValue | None, str | None, str | None]:
    candidates: list[tuple[StructuredValue, str, str, tuple[int, int, int]]] = []
    names = [
        mapping.paper_variable_name,
        mapping.standard_name,
        column.get("display_name"),
        column.get("name"),
    ]
    quantities = {
        name
        for name in (
            _quantity(column, mapping),
            _quantity_from_text(str(mapping.paper_variable_name or "")),
            _quantity_from_text(str(mapping.standard_name or "")),
        )
        if name
    }
    role_order = {
        "x": ("variables", "conditions", "results", "methods", "materials"),
        "group": ("variables", "conditions", "results", "methods", "materials"),
        "y": ("results", "variables", "conditions", "methods", "materials"),
        "value": ("results", "variables", "conditions", "methods", "materials"),
    }.get(mapping.role, ("variables", "results", "conditions", "methods", "materials"))
    for category in role_order:
        for index, entry in enumerate(getattr(record, category)):
            if entry.name == mapping.paper_variable_name or entry.name == mapping.standard_name:
                candidate = True
            elif any(
                name and _normalize_key(str(name)) == _normalize_key(entry.name) for name in names
            ):
                candidate = True
            else:
                candidate = _entry_quantity(entry) in quantities if quantities else False
            if not candidate:
                continue
            path = f"{category}[{index}].{entry.name}"
            has_number = bool(_entry_numbers(entry)) or bool(entry.unit)
            exact = int(
                bool(mapping.paper_variable_name)
                and _normalize_key(entry.name)
                == _normalize_key(str(mapping.paper_variable_name))
            )
            category_rank = role_order.index(category)
            candidates.append(
                (
                    entry,
                    category,
                    path,
                    (0 if has_number else 1, 0 if exact else 1, category_rank),
                )
            )
    if not candidates:
        return None, None, None
    candidates.sort(key=lambda item: item[3])
    entry, category, path, _rank = candidates[0]
    return entry, category, path


def _entry_quantity(entry: StructuredValue) -> str | None:
    return _quantity_from_text(entry.name) or _quantity_from_text(entry.raw_value)


def _quantity(column: dict[str, Any], mapping: VariableMapping | None) -> str | None:
    values = [
        column.get("display_name"),
        column.get("name"),
        mapping.standard_name if mapping else None,
        mapping.paper_variable_name if mapping else None,
    ]
    for value in values:
        quantity = _quantity_from_text(str(value or ""))
        if quantity:
            return quantity
    return None


def _quantity_from_text(text: str) -> str | None:
    key = _normalize_key(text)
    if key in QUANTITY_ALIASES:
        return QUANTITY_ALIASES[key]
    # A header may carry its unit: "温度(℃)" -> "温度".
    stripped = re.sub(r"[\(\[（【].*?[\)\]）】]", "", str(text))
    key = _normalize_key(stripped)
    return QUANTITY_ALIASES.get(key)


def _quantity_label(name: str) -> str:
    return label_for(name) if name else "未知变量"


def _explicit_paper_name(mapping: VariableMapping, entry: StructuredValue) -> bool:
    return bool(
        mapping.paper_variable_name
        and _normalize_key(mapping.paper_variable_name) == _normalize_key(entry.name)
    )


def _names_match(mapping: VariableMapping, entry: StructuredValue) -> bool:
    left = _quantity_from_text(str(mapping.standard_name or "")) or _quantity_from_text(
        str(mapping.column_name or "")
    )
    right = _entry_quantity(entry)
    if left and right:
        return left == right
    return _normalize_key(mapping.standard_name or mapping.column_name) == _normalize_key(entry.name)


def _entry_numbers(entry: StructuredValue | None) -> list[float]:
    if entry is None:
        return []
    if isinstance(entry.normalized_value, (int, float)):
        return [float(entry.normalized_value)]
    quantity = parse_quantity(entry.raw_value or "")
    if quantity.number is not None:
        return [float(quantity.number)]
    return [float(value) for value in quantity.numbers if value is not None]


def _entry_range(entry: StructuredValue) -> tuple[float, float] | None:
    numbers = _entry_numbers(entry)
    if not numbers:
        return None
    return (min(numbers), max(numbers))


def _condition_values(entries: Sequence[StructuredValue]) -> list[Any]:
    out: list[Any] = []
    for entry in entries:
        numbers = _entry_numbers(entry)
        if numbers:
            out.extend(numbers)
        elif entry.raw_value:
            out.append(entry.raw_value)
    return out


def _condition_values_from_context(raw: dict[str, Any]) -> list[Any]:
    values = raw.get("values")
    if isinstance(values, list):
        return [_coerce_value(value) for value in values]
    if raw.get("value") is not None:
        return [_coerce_value(raw.get("value"))]
    quantity = parse_quantity(str(raw.get("raw_value") or ""))
    if quantity.number is not None:
        return [quantity.number]
    return [value for value in quantity.numbers if value is not None]


def _coerce_value(value: Any) -> Any:
    number = _as_number(value)
    return number if number is not None else value


def _column_values(table: DatasetTable, column: dict[str, Any]) -> list[Any]:
    if column.get("data_type") in ("number", "mixed"):
        values, _notes = numeric_column(table, column)
        # A condition column is usually constant down the rows: three identical
        # 25 °C cells are one condition, not three alternative conditions.
        unique: dict[float, float] = {}
        for value in values:
            unique.setdefault(round(float(value), 9), float(value))
        return sorted(unique.values())
    name = str(column.get("name"))
    out: list[str] = []
    for row in table.rows:
        value = str(row.get(name, "")).strip()
        if value and value not in out:
            out.append(value)
    return out


def _numbers(values: Iterable[Any]) -> bool:
    return all(isinstance(value, (int, float)) for value in values)


def _unique_numbers(values: Sequence[Any]) -> list[float]:
    out: list[float] = []
    seen: set[float] = set()
    for value in values:
        number = _as_number(value)
        if number is None:
            continue
        key = round(number, 9)
        if key in seen:
            continue
        seen.add(key)
        out.append(number)
    return out


def _common_values(left: Sequence[Any], right: Sequence[Any]) -> list[Any]:
    def key(value: Any) -> Any:
        if isinstance(value, (int, float)):
            return round(float(value), 9)
        return str(value).strip().lower()

    right_keys = {key(value) for value in right}
    return [value for value in left if key(value) in right_keys]


def _as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _values_text(values: Sequence[Any], unit: str | None) -> str:
    if not values:
        return "未报告"
    if len(values) == 1:
        return f"{_fmt(values[0])}{(' ' + unit) if unit else ''}"
    if _numbers(values):
        return f"{_fmt(min(values))}–{_fmt(max(values))}{(' ' + unit) if unit else ''}"
    return "、".join(str(value) for value in values) + (f" {unit}" if unit else "")


def _dataset_value_text(summary: dict[str, Any], unit: str | None) -> str:
    values = [value for value in summary.get("values") or [] if isinstance(value, (int, float))]
    if values:
        return _values_text(values, unit)
    if summary.get("n"):
        return f"n={summary.get('n')}"
    return "未报告"


def _range_text(value_range: tuple[float, float] | None) -> str:
    if not value_range:
        return "未报告"
    return f"{_fmt(value_range[0])}–{_fmt(value_range[1])}"


def _fmt(value: Any) -> str:
    number = _as_number(value)
    if number is None:
        return str(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def _unit_from_raw(raw: str) -> str | None:
    quantity = parse_quantity(raw)
    return normalize_unit(quantity.unit_raw)


def _texts_match(left: str, right: str) -> bool:
    left_key, right_key = _normalize_text(left), _normalize_text(right)
    if not left_key or not right_key:
        return False
    return left_key in right_key or right_key in left_key


def _text_similarity(left: str, right: str) -> float:
    """Jaccard overlap of character bigrams; only used to ask, never to equate."""

    left_key, right_key = _normalize_text(left), _normalize_text(right)
    if not left_key or not right_key:
        return 0.0
    left_pairs, right_pairs = _bigrams(left_key), _bigrams(right_key)
    union = left_pairs | right_pairs
    return len(left_pairs & right_pairs) / len(union) if union else 0.0


def _texts_overlap(left: Sequence[str], right: Sequence[str]) -> bool:
    return bool(_overlap_pairs(left, right))


def _overlap_text(left: Sequence[str], right: Sequence[str]) -> str:
    pairs = _overlap_pairs(left, right)
    return "、".join(f"{a} / {b}" for a, b in pairs[:3]) or "无"


def _overlap_pairs(left: Sequence[str], right: Sequence[str]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for left_text in left:
        left_method = _method_key(left_text)
        for right_text in right:
            right_method = _method_key(right_text)
            if left_method and left_method == right_method:
                pairs.append((left_text, right_text))
                continue
            if _texts_match(left_text, right_text):
                pairs.append((left_text, right_text))
                continue
            if _bigrams(_normalize_text(left_text)) & _bigrams(_normalize_text(right_text)):
                score = len(
                    _bigrams(_normalize_text(left_text)) & _bigrams(_normalize_text(right_text))
                ) / max(
                    1,
                    len(_bigrams(_normalize_text(left_text)) | _bigrams(_normalize_text(right_text))),
                )
                if score >= 0.6:
                    pairs.append((left_text, right_text))
    return pairs


def _method_key(text: str) -> str | None:
    return METHOD_ALIASES.get(_normalize_key(text))


def _bigrams(text: str) -> set[str]:
    return {text[index : index + 2] for index in range(max(0, len(text) - 1))}


def _paper_side(
    *,
    record: ExperimentInfo,
    entry: StructuredValue | None,
    path: str | None,
    category: str | None,
    evidence_ids: list[str],
    value: Any = None,
    unit: str | None = None,
) -> dict[str, Any]:
    return {
        "side": "paper",
        "source_type": "experiment_info",
        "paper_id": record.paper_id,
        "experiment_info_id": record.id,
        "field": path,
        "category": category,
        "value": value if value is not None else (entry.raw_value if entry else None),
        "unit": unit if unit is not None else (entry.unit if entry else None),
        "normalized_value": entry.normalized_value if entry else None,
        "normalized_unit": entry.normalized_unit if entry else None,
        "review_status": entry.review_status if entry else None,
        "status": "reported" if entry is not None else "not_reported",
        "evidence_ids": list(evidence_ids),
    }


def _paper_condition_side(
    record: ExperimentInfo,
    name: str,
    entries: list[StructuredValue],
    evidence_ids: list[str],
) -> dict[str, Any]:
    values = _condition_values(entries)
    unit = entries[0].unit if entries else None
    return {
        "side": "paper",
        "source_type": "experiment_info",
        "paper_id": record.paper_id,
        "experiment_info_id": record.id,
        "field": f"conditions.{name}",
        "item": name,
        "value": _values_text(values, unit) if values else (entries[0].raw_value if entries else None),
        "values": values,
        "unit": unit,
        "review_status": entries[0].review_status if entries else None,
        "status": "reported" if entries else "not_reported",
        "evidence_ids": list(evidence_ids),
    }


def _dataset_side(
    *,
    table: DatasetTable,
    column: dict[str, Any],
    value: Any,
    unit: str | None,
    summary: dict[str, Any] | None = None,
    field: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "side": "dataset",
        "source_type": "dataset_column",
        "dataset_id": table.dataset.id,
        "dataset_name": table.dataset.name,
        "field": field or str(column.get("name")),
        "value": value,
        "unit": unit,
        "data_type": column.get("data_type"),
        "status": "reported" if value not in (None, "") else "not_reported",
        "evidence_ids": [],
    }
    if summary:
        payload["summary"] = {
            key: summary.get(key)
            for key in ("n", "mean", "sd", "min", "max", "median")
            if summary.get(key) is not None
        }
        payload["summary_source"] = summary.get("summary_source")
    if extra:
        payload.update(extra)
    return payload


def _summary_public(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "n": summary.get("n"),
        "mean": summary.get("mean"),
        "sd": summary.get("sd"),
        "min": summary.get("min"),
        "max": summary.get("max"),
        "median": summary.get("median"),
        "summary_source": summary.get("summary_source"),
    }


def _valid_evidence(
    evidence_ids: Iterable[str], broker: EvidenceBroker, warnings: list[str]
) -> list[str]:
    kept: list[str] = []
    for evidence_id in evidence_ids:
        if not evidence_id:
            continue
        if broker.span(evidence_id) is None:
            warnings.append(
                f"证据片段 {evidence_id} 不属于当前课题盒子或已不存在，相关论文事实未作为引用。"
            )
            continue
        if evidence_id not in kept:
            kept.append(evidence_id)
    return kept


def _comparison_quantities(
    mappings: Sequence[VariableMapping], data_context: dict[str, Any]
) -> set[str]:
    out: set[str] = set()
    for mapping in mappings:
        if mapping.role == "x":
            quantity = _quantity_from_text(str(mapping.standard_name or "")) or _quantity_from_text(
                str(mapping.paper_variable_name or "")
            )
            if quantity:
                out.add(quantity)
    for raw in data_context.get("comparison_variables") or []:
        quantity = _quantity_from_text(str(raw))
        if quantity:
            out.add(quantity)
    return out


def _overall_status(checks: Sequence[ComparisonCheck]) -> str:
    if not checks:
        return "needs_confirmation"
    if any(check.status == "mismatch" and check.blocking for check in checks):
        return "not_comparable"
    if any(
        check.blocking
        and check.status in ("conversion_required", "needs_confirmation", "not_reported")
        for check in checks
    ):
        return "needs_confirmation"
    return "comparable"


def _summary_text(checks: Sequence[ComparisonCheck], status: str) -> str:
    counts: dict[str, int] = {}
    for check in checks:
        counts[check.status] = counts.get(check.status, 0) + 1
    parts = [
        f"共核对 {len(checks)} 项："
        + "，".join(
            f"{STATUS_LABELS.get(key, key)} {value} 项"
            for key, value in sorted(counts.items())
        )
        + "。"
    ]
    if status == "comparable":
        parts.append(
            "关键变量定义、单位、实验条件与测量方法均已核实，可继续比较或拟合。"
        )
        open_items = [
            check.item_label
            for check in checks
            if not check.blocking and check.status == "not_reported"
        ]
        if open_items:
            parts.append(
                "以下样本范围信息未报告，不影响单位/条件可比性，但已在逐项结果中标注："
                + "、".join(dict.fromkeys(open_items))
                + "。"
            )
    elif status == "not_comparable":
        blockers = [
            f"{check.item_label}：{check.difference.rstrip('。')}"
            for check in checks
            if check.status == "mismatch" and check.blocking
        ]
        parts.append("当前不能合并比较或拟合。原因：" + "；".join(blockers[:4]) + "。")
        parts.append("可分别呈现，或按条件分组后比较。")
    else:
        pending = [
            f"{check.item_label}：{check.display_headline}"
            for check in checks
            if check.blocking
            and check.status in ("conversion_required", "needs_confirmation", "not_reported")
        ]
        parts.append("仍需确认：" + "；".join(dict.fromkeys(pending[:6])) + "。")
        if any(check.status == "conversion_required" for check in checks):
            parts.append("存在可用的受控换算规则，但换算尚未确认执行。")
    return "".join(parts)


def _limitations(
    checks: Sequence[ComparisonCheck], data_context: dict[str, Any]
) -> list[str]:
    limitations: list[str] = []
    if any(check.status == "conversion_required" for check in checks):
        limitations.append("存在单位差异；未确认执行的换算没有用于任何数值比较或拟合。")
    if any(check.status == "not_reported" for check in checks):
        limitations.append("未报告的条件保持未确认，不视为与另一侧相同。")
    if not data_context.get("method") and not data_context.get("methods"):
        limitations.append("数据侧未提供测量方法或仪器说明，方法核对只能依据论文侧描述。")
    limitations.append("核对只覆盖本次映射的变量与论文记录中报告的条目；未列出的条件未核对。")
    limitations.append("数值来自 CSV 列与实验卡片原文，未经过语言模型改写。")
    return limitations


def _metrics(checks: Sequence[ComparisonCheck]) -> list[dict[str, Any]]:
    metrics: list[dict[str, Any]] = []
    for dimension in DIMENSIONS:
        subset = [check for check in checks if check.dimension == dimension]
        metrics.append(
            {
                "name": f"checks.{dimension}.total",
                "value": len(subset),
                "unit": None,
            }
        )
        for status in CHECK_STATUSES:
            count = sum(1 for check in subset if check.status == status)
            if count:
                metrics.append(
                    {
                        "name": f"checks.{dimension}.{status}",
                        "value": count,
                        "unit": None,
                    }
                )
    return metrics


def _mapping_prompt(tables: Sequence[DatasetTable]) -> NeedsInput:
    options: list[dict[str, Any]] = []
    for table in tables:
        for column in table.dataset.columns:
            options.append(
                {
                    "kind": "column",
                    "dataset_id": table.dataset.id,
                    "column_name": column.get("name"),
                    "data_type": column.get("data_type"),
                    "unit": column.get("unit"),
                    "label": f"{table.dataset.name} · {column.get('display_name') or column.get('name')}",
                }
            )
    return NeedsInput(
        field="variable_mappings.value",
        prompt="请指定要与论文变量核对的数值列，以及本次比较的自变量列。",
        reason="可比性核对至少需要一个变量映射",
        task_type="data_analysis",
        options=options,
    )


def _title(tables: Sequence[DatasetTable], records: Sequence[ExperimentInfo]) -> str:
    datasets = "、".join(table.dataset.name for table in tables) or "盒内数据"
    papers = "、".join(
        dict.fromkeys(record.paper_id for record in records if record.paper_id)
    ) or "论文"
    return f"条件与单位核对：{datasets} vs {papers}"


def _refused(
    request: TaskRequest,
    context: BoxContext,
    code: str,
    needs: list[NeedsInput],
    *,
    details: dict[str, Any] | None = None,
    message: str | None = None,
) -> TaskResult:
    merged = dict(details or {})
    merged.setdefault("box_id", context.box_id)
    merged["missing"] = [item.field for item in needs]
    return TaskResult.refused(
        task_type="data_analysis",
        box_id=context.box_id,
        error=TaskError(code, message=message, details=merged).error_info,
        needs_input=needs,
        request_id=request.request_id,
    )


def _table_for(tables: Sequence[DatasetTable], dataset_id: str) -> DatasetTable:
    for table in tables:
        if table.dataset.id == dataset_id:
            return table
    raise KeyError(dataset_id)


def _normalize_key(text: Any) -> str:
    return re.sub(r"[\s_\-/()（）\[\]【】《》\"'“”·]+", "", str(text or "")).lower()


def _normalize_text(text: Any) -> str:
    return re.sub(r"[\s_\-/()（）\[\]【】《》\"'“”，,。；;：:]+", "", str(text or "")).lower()


# Short alias for callers that read better as `check_comparability(...)`.
check_comparability = build_comparability
