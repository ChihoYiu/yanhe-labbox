"""Task 5.5 — 拟合前确认 (fit preflight and confirmation).

The fit gate exists because a slope computed from the wrong rows is worse than no
slope at all. The order is fixed and server-enforced:

1. read the box's datasets, papers and experiment cards, and task 5.4's
   comparability checks;
2. prove the inputs are *raw observations*, not a paper's reported rate
   constants, R² or summary means;
3. check the model, x/y meanings, units, control conditions, measurement method
   and sample scope, and turn every difference into a check row;
4. stop when anything is blocking, or return the confirmation list and do **not**
   call :func:`labbox.tasks.statistics.linear_fit`;
5. bind a confirmation to a fingerprint over the box, data, mappings and fit
   configuration; rebuild that fingerprint before execution so any change makes
   the old confirmation stale;
6. only then run the fit, and save the inputs, model, conversions, grouping,
   confirmation and limitations on the ``AnalysisResult``.

``fit_state`` is separate from ``processing_status`` on purpose. Waiting for the
user, running the fit and being blocked are different states; collapsing them
into ``processing`` would hide which one the screen is in.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.boxscope.context import BoxContext
from labbox.experiments.card import label_for
from labbox.extraction.extractor import extract_from_store
from labbox.extraction.models import ExperimentInfo, StructuredValue
from labbox.parsing.models import ProcessingStatus, ReviewStatus, new_id, utc_now

from .analysis import (
    CURVE_FIT,
    AnalysisResult,
    AnalysisStore,
    ChartSpec,
    VariableMapping,
    _mapping_objects,
    _ratio_unit,
)
from .comparability import (
    CONDITION_QUANTITIES,
    ComparisonCheck,
    _column_values,
    _condition_values_from_context,
    _entry_quantity,
    _find_paper_entry,
    _normalize_key,
    _quantity_from_text,
    _valid_evidence,
    build_comparability,
)
from .datasets import DatasetStore, DatasetTable, column_unit, find_column
from .errors import (
    FIT_ALIGNMENT_UNKNOWN,
    FIT_CONDITION_INCOMPATIBLE,
    FIT_CONFIRMATION_INCOMPLETE,
    FIT_CONFIRMATION_INVALID,
    FIT_CONFIRMATION_REQUIRED,
    FIT_CONFIRMATION_STALE,
    FIT_EXECUTION_FAILED,
    FIT_GROUP_TOO_SMALL,
    FIT_GROUPING_REQUIRED,
    FIT_METHOD_INCOMPATIBLE,
    FIT_MODEL_UNSUPPORTED,
    FIT_NO_RAW_OBSERVATIONS,
    FIT_PREFLIGHT_BLOCKED,
    FIT_PREFLIGHT_NOT_FOUND,
    FIT_SOURCE_IS_SUMMARY,
    FIT_UNIT_INCOMPATIBLE,
    FIT_UNIT_UNKNOWN,
    FIT_VARIABLE_MEANING_MISMATCH,
    FIT_VARIABLE_MISSING,
    INPUT_FIELDS,
    TaskError,
)
from .evidence import EvidenceBroker
from .models import NeedsInput, TaskRequest, TaskResult
from .statistics import MIN_POINTS_FOR_FIT, linear_fit
from .units import (
    ConversionRule,
    conversion_rule,
    convert_values,
    is_known,
    same_unit,
)

FIT_STATES = (
    "blocked",
    "awaiting_confirmation",
    "confirmed",
    "running",
    "completed",
    "failed",
)
FIT_MODES = ("single_source", "cross_source_merge", "grouped_fit")

MODEL_NAME = "linear"
SUPPORTED_MODELS = {
    MODEL_NAME: {
        "name": MODEL_NAME,
        "label": "最小二乘线性拟合",
        "formula": "y = slope × x + intercept",
        "applicability": (
            "成对数值型自变量/因变量，至少 3 个有效观测点且 x 有变化；"
            "只对观测区间内的关系成立，区间外为外推。"
        ),
        "supported": True,
    }
}

CHECK_STATUSES = (
    "match",
    "needs_confirmation",
    "conversion_required",
    "not_reported",
    "mismatch",
)

DIMENSION_LABELS = {
    "source": "数据来源",
    "raw_observations": "原始观测",
    "model": "拟合模型",
    "variable_meaning": "变量含义",
    "unit": "单位",
    "experimental_conditions": "实验条件",
    "measurement_method": "测量方法",
    "sample_scope": "样本范围",
    "fit_range": "拟合范围",
    "grouping": "分组方案",
    "alignment": "行对齐",
}

STATUS_LABELS = {
    "match": "一致",
    "needs_confirmation": "待确认",
    "conversion_required": "需按规则换算",
    "not_reported": "未报告",
    "mismatch": "不兼容",
    "blocked": "阻断",
}

ACTION_LABELS = {
    "proceed": "可继续预检查",
    "confirm_mapping": "请确认变量映射",
    "confirm_conversion": "请确认单位换算",
    "confirm_grouping": "请确认分组方案",
    "confirm_fit_range": "请确认拟合范围",
    "confirm_alignment": "请确认行对齐",
    "provide_information": "需补充信息",
    "provide_raw_data": "需补充原始观测数据",
    "separate_analysis": "分别拟合，不合并",
    "stop": "停止拟合",
}

CONFIRM_MAPPING = "confirm_mapping"
CONFIRM_CONVERSION = "confirm_conversion"
CONFIRM_GROUPING = "confirm_grouping"
CONFIRM_FIT_RANGE = "confirm_fit_range"
CONFIRM_ALIGNMENT = "confirm_alignment"

_SUMMARY_COLUMN_RE = re.compile(
    r"拟合|模型|参数|优度|斜率|截距|速率常数|rate[_ ]?constant|r\s*[²2]|"
    r"kinetic|isotherm|coefficient",
    re.IGNORECASE,
)
_SUMMARY_NAMES = {
    "correlation_coefficient",
    "coefficient_of_determination",
    "rate_constant",
    "kinetic_model",
    "isotherm_model",
    "equilibrium_capacity",
    "removal_efficiency",
    "removal_rate",
    "max_capacity",
}
_FIT_OPTION_KEYS = (
    "model",
    "target_units",
    "x_unit",
    "y_unit",
    "group_by",
    "fit_range",
    "align_by",
    "fit_sources",
)


@dataclass
class FitCheck:
    """One auditable preflight row, shaped like task 5.4's comparison check."""

    dimension: str
    item: str
    item_label: str
    status: str
    difference: str = ""
    impact: str = ""
    action: str = "proceed"
    blocking: bool = False
    left: dict[str, Any] = field(default_factory=dict)
    right: dict[str, Any] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)
    evidence_ids: list[str] = field(default_factory=list)
    conversion: dict[str, Any] | None = None
    confirmation_id: str | None = None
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
            "source": dict(self.source),
            "difference": self.difference,
            "impact": self.impact,
            "action": self.action,
            "action_label": ACTION_LABELS.get(self.action, self.action),
            "display": {
                "headline": self.difference or f"{self.item_label}{self.status_label}",
                "detail": self.impact,
            },
            "conversion": dict(self.conversion) if self.conversion else None,
            "confirmation_id": self.confirmation_id,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass
class FitSource:
    """A dataset, paper or experiment card that took part in the preflight."""

    source_type: str
    source_id: str
    label: str | None = None
    role: str = "fit_source"
    dataset_id: str | None = None
    paper_id: str | None = None
    experiment_info_id: str | None = None
    raw_observation_count: int = 0
    numeric_x_count: int = 0
    numeric_y_count: int = 0
    row_count: int | None = None
    versions: dict[str, Any] = field(default_factory=dict)
    reported_parameters: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "source_id": self.source_id,
            "label": self.label,
            "role": self.role,
            "dataset_id": self.dataset_id,
            "paper_id": self.paper_id,
            "experiment_info_id": self.experiment_info_id,
            "raw_observation_count": self.raw_observation_count,
            "numeric_x_count": self.numeric_x_count,
            "numeric_y_count": self.numeric_y_count,
            "row_count": self.row_count,
            "versions": dict(self.versions),
            "reported_parameters": [dict(item) for item in self.reported_parameters],
            "warnings": list(self.warnings),
        }


@dataclass
class _Series:
    """Paired observations of one source, before the confirmed units/grouping apply."""

    dataset_id: str
    dataset_name: str
    x_column: str
    y_column: str
    x_unit: str | None
    y_unit: str | None
    group_column: str | None
    points: list[tuple[float, float, str | None]] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    alignment: dict[str, Any] | None = None


@dataclass
class FitPreflight:
    """The report the UI renders before any fit code is allowed to run."""

    preflight_id: str
    box_id: str
    fit_state: str
    fit_mode: str
    model: dict[str, Any]
    sources: list[FitSource]
    variables: dict[str, Any]
    checks: list[FitCheck]
    confirmations_required: list[dict[str, Any]]
    blocking_reasons: list[dict[str, Any]]
    warnings: list[str]
    next_actions: list[dict[str, Any]]
    fingerprint: str
    fingerprint_parts: dict[str, Any]
    comparability: dict[str, Any]
    request: dict[str, Any]
    input_snapshot: dict[str, Any]
    fit_range: dict[str, Any]
    grouping: dict[str, Any] | None
    unit_plan: dict[str, Any]
    summary: str
    limitations: list[str]
    evidence_ids: list[str]
    created_at: str = field(default_factory=utc_now)
    # Internal execution material; never serialised into the report.
    mappings: list[VariableMapping] = field(default_factory=list, repr=False, compare=False)
    tables: list[DatasetTable] = field(default_factory=list, repr=False, compare=False)
    records: list[ExperimentInfo] = field(default_factory=list, repr=False, compare=False)
    series: list[_Series] = field(default_factory=list, repr=False, compare=False)

    @property
    def blocked(self) -> bool:
        return bool(self.blocking_reasons)

    @property
    def waiting(self) -> bool:
        return bool(self.confirmations_required) and not self.blocked

    @property
    def comparability_status(self) -> str:
        if self.blocked:
            return "not_comparable"
        if self.waiting:
            return "needs_confirmation"
        return "comparable"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "preflight_id": self.preflight_id,
            "box_id": self.box_id,
            "fit_state": self.fit_state,
            "fit_mode": self.fit_mode,
            "comparability_status": self.comparability_status,
            "model": dict(self.model),
            "sources": [source.to_dict() for source in self.sources],
            "variables": {
                key: _plain(value) for key, value in self.variables.items()
            },
            "checks": [check.to_dict() for check in self.checks],
            "confirmations_required": [
                _plain(item) for item in self.confirmations_required
            ],
            "blocking_reasons": [_plain(item) for item in self.blocking_reasons],
            "warnings": list(self.warnings),
            "next_actions": [_plain(item) for item in self.next_actions],
            "snapshot": {
                "fingerprint": self.fingerprint,
                "fingerprint_parts": _plain(self.fingerprint_parts),
                "preflight_id": self.preflight_id,
                "created_at": self.created_at,
            },
            "comparability": _plain(self.comparability),
            "request": _plain(self.request),
            "input_snapshot": _plain(self.input_snapshot),
            "fit_range": _plain(self.fit_range),
            "grouping": _plain(self.grouping) if self.grouping else None,
            "unit_plan": _plain(self.unit_plan),
            "summary": self.summary,
            "limitations": list(self.limitations),
            "evidence_ids": list(self.evidence_ids),
            "created_at": self.created_at,
        }


# --- public handlers ---------------------------------------------------------


def run_curve_fit(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    datasets: DatasetStore,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
    store: AnalysisStore | None = None,
    persist: bool = True,
) -> TaskResult:
    """Preflight a ``curve_fit``, or run it when the request carries a confirmation."""

    if request.fit_confirmation is not None or request.analysis_id:
        return confirm_fit(
            request.analysis_id or "",
            request.fit_confirmation,
            context=context,
            broker=broker,
            datasets=datasets,
            experiments=experiments,
            analyses=analyses or store,
            store=store,
            request_id=request.request_id,
            user_id=request.user_id,
        )

    preflight = build_fit_preflight(
        request,
        context=context,
        broker=broker,
        datasets=datasets,
        experiments=experiments,
        analyses=analyses or store,
    )
    record = _analysis_from_preflight(preflight, request)
    if persist and store is not None:
        store.add(record)

    if preflight.fit_state == "confirmed" and not request.fit_options.get("preflight_only"):
        confirmation = _automatic_confirmation(preflight, request, record)
        return _execute_fit(
            preflight,
            record,
            confirmation,
            request=request,
            context=context,
            broker=broker,
            store=store,
            persist=persist,
        )
    return _preflight_result(preflight, record, request, context, persist=persist)


def confirm_fit(
    analysis_id: str,
    confirmation: dict[str, Any],
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    datasets: DatasetStore,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
    store: AnalysisStore | None = None,
    request_id: str | None = None,
    user_id: str | None = None,
    persist: bool = True,
) -> TaskResult:
    """Approve a stored preflight and run it only after it still matches its fingerprint."""

    request_id = request_id or new_id()
    store = store if store is not None else analyses
    stored = analyses.get(analysis_id, context.box_id) if analyses and analysis_id else None
    if stored is None:
        return _failure(
            context,
            request_id,
            FIT_PREFLIGHT_NOT_FOUND,
            details={"analysis_id": analysis_id, "box_id": context.box_id},
            needs=[_needs_input("analysis_id", "请提供要确认的拟合预检查记录。", "预检查不存在或不属于当前盒子")],
        )
    if stored.analysis_type != CURVE_FIT or not stored.fit_preflight:
        return _failure(
            context,
            request_id,
            FIT_PREFLIGHT_NOT_FOUND,
            details={"analysis_id": analysis_id, "box_id": context.box_id},
            needs=[_needs_input("analysis_id", "该记录不是拟合预检查，无法确认。", "记录类型不符")],
        )
    if stored.fit_state == "blocked":
        return _failure(
            context,
            request_id,
            FIT_PREFLIGHT_BLOCKED,
            details={
                "analysis_id": stored.id,
                "box_id": context.box_id,
                "blocking_reasons": (stored.fit_preflight or {}).get(
                    "blocking_reasons"
                )
                or [],
            },
            needs=[
                _needs_input(
                    "fit_data",
                    "该拟合预检查已被阻断，确认不能消除阻断项；请补充原始数据、分组或改为分开分析。",
                    "阻断项不能通过确认绕过",
                )
            ],
            analysis=stored,
        )
    if stored.fit_state == "completed":
        return TaskResult.ok(
            task_type="data_analysis",
            box_id=context.box_id,
            status=ProcessingStatus.COMPLETED,
            data={
                "analysis": stored.to_dict(),
                "analysis_id": stored.id,
                "fit_state": "completed",
                "fit_preflight": stored.fit_preflight,
                "fit_confirmation": stored.fit_confirmation,
                "comparability_status": stored.comparability_status,
                "computed_by": "labbox.tasks.statistics",
                "fit_executed": False,
            },
            answer=stored.summary,
            warnings=list(dict.fromkeys([*stored.warnings, "该拟合已执行完成，本次未重复计算。"])),
            request_id=request_id,
        )

    error = _validate_confirmation(stored, confirmation, should_confirm=True)
    if error is not None:
        return _failure(
            context,
            request_id,
            error[0],
            details=error[1],
            needs=[_needs_input("fit_confirmation", error[2], "确认无效或已失效")],
            analysis=stored,
        )

    request = _request_from_record(stored)
    if user_id and request.user_id and user_id != request.user_id:
        return _failure(
            context,
            request_id,
            FIT_CONFIRMATION_INVALID,
            details={"box_id": context.box_id, "reason": "user_mismatch"},
            needs=[_needs_input("fit_confirmation", "确认必须由发起预检查的用户提交。", "用户不一致")],
            analysis=stored,
        )

    fresh = build_fit_preflight(
        request,
        context=context,
        broker=broker,
        datasets=datasets,
        experiments=experiments,
        analyses=analyses or store,
    )
    if fresh.fingerprint != stored.fit_fingerprint:
        new_record = _analysis_from_preflight(fresh, request)
        if persist and store is not None:
            store.add(new_record)
        return _failure(
            context,
            request_id,
            FIT_CONFIRMATION_STALE,
            details={
                "analysis_id": analysis_id,
                "new_analysis_id": new_record.id,
                "expected_fingerprint": stored.fit_fingerprint,
                "current_fingerprint": fresh.fingerprint,
                "box_id": context.box_id,
            },
            needs=[
                _needs_input(
                    "fit_confirmation",
                    "数据、映射、单位或拟合配置已经变化，请查看新的预检查后重新确认。",
                    "确认指纹与当前输入不一致",
                    options=[
                        {
                            "kind": "analysis",
                            "analysis_id": new_record.id,
                            "label": "查看新的拟合预检查",
                        }
                    ],
                )
            ],
            analysis=new_record,
            preflight=fresh,
        )
    if fresh.blocked:
        record = _analysis_from_preflight(fresh, request)
        if persist and store is not None:
            store.add(record)
        return _preflight_result(
            fresh,
            record,
            request,
            context,
            persist=persist,
            extra_warnings=["确认所对应的输入已经变为不可拟合，未执行拟合。"],
            request_id=request_id,
        )

    incomplete = _confirmation_gap(fresh, confirmation)
    if incomplete:
        return _failure(
            context,
            request_id,
            FIT_CONFIRMATION_INCOMPLETE,
            details={
                "analysis_id": analysis_id,
                "missing_items": incomplete,
                "box_id": context.box_id,
            },
            needs=[
                _needs_input(
                    "fit_confirmation",
                    "请逐项确认模型、变量映射、单位换算、分组方案和拟合范围。",
                    "确认未覆盖全部待确认项",
                    options=[{"kind": "confirmation_item", "id": item} for item in incomplete],
                )
            ],
            analysis=stored,
        )

    fresh.preflight_id = stored.fit_preflight.get("preflight_id") or fresh.preflight_id
    record = _analysis_from_preflight(fresh, request, id=stored.id)
    record.fit_state = "confirmed"
    record.processing_status = ProcessingStatus.PROCESSING.value
    if persist and store is not None:
        store.add(record)
    record.fit_state = "running"
    if persist and store is not None:
        store.add(record)

    return _execute_fit(
        fresh,
        record,
        confirmation,
        request=request,
        context=context,
        broker=broker,
        store=store,
        persist=persist,
        request_id=request_id,
        user_id=user_id,
    )


# --- preflight ---------------------------------------------------------------


def build_fit_preflight(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    datasets: DatasetStore,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
) -> FitPreflight:
    """Build the complete fit preflight without calling any fitting code."""

    fit_options = dict(request.fit_options or {})
    data_context = dict(request.data_context or {})
    warnings: list[str] = []
    checks: list[FitCheck] = []
    blocking: list[dict[str, Any]] = []
    confirmations: list[dict[str, Any]] = []

    model = _model_spec(fit_options)
    tables, source_issues = _resolve_tables(request, context, datasets)
    for issue in source_issues:
        _block(
            checks,
            blocking,
            dimension="source",
            item=issue.get("dataset_id") or "dataset",
            item_label="数据来源",
            code=issue["code"],
            message=issue["message"],
            source={"side": "dataset", "dataset_id": issue.get("dataset_id")},
            action="provide_information",
        )

    records, paper_warnings = _resolve_paper_records(
        request,
        context=context,
        broker=broker,
        experiments=experiments,
    )
    warnings.extend(paper_warnings)
    paper_as_fit_source = _paper_requested_as_source(fit_options) and bool(records)
    if paper_as_fit_source:
        _block(
            checks,
            blocking,
            dimension="raw_observations",
            item="paper_sources",
            item_label="原始观测",
            code=FIT_SOURCE_IS_SUMMARY,
            message=(
                "请求把论文侧作为拟合来源，但实验卡片只有汇总值、速率常数或"
                "拟合优度，没有原始观测点，不能与数据行合并拟合。"
            ),
            source={"side": "paper"},
            action="provide_raw_data",
            details={
                "reported_parameters": [
                    item for record in records for item in _reported_parameters(record)
                ]
            },
        )

    mappings, mapping_problems = _mapping_objects(request.variable_mappings, tables)
    for problem in mapping_problems:
        _block(
            checks,
            blocking,
            dimension="variable_meaning",
            item=problem.field,
            item_label="变量映射",
            code=FIT_VARIABLE_MISSING,
            message=problem.prompt,
            source={"side": "request", "field": problem.field},
            action="confirm_mapping",
            options=problem.options,
        )

    x_mappings = [item for item in mappings if item.role == "x"]
    y_mappings = [item for item in mappings if item.role == "y"]
    if not y_mappings:
        y_mappings = [item for item in mappings if item.role == "value"]
    group_map = next((item for item in mappings if item.role == "group"), None)

    if not x_mappings:
        _block(
            checks,
            blocking,
            dimension="variable_meaning",
            item="x",
            item_label="自变量",
            code=FIT_VARIABLE_MISSING,
            message="拟合需要明确的自变量列（x），当前请求没有提供。",
            source={"side": "request", "field": "variable_mappings.x"},
            action="confirm_mapping",
            options=_column_options(tables, role="x"),
        )
    if not y_mappings:
        _block(
            checks,
            blocking,
            dimension="variable_meaning",
            item="y",
            item_label="因变量",
            code=FIT_VARIABLE_MISSING,
            message="拟合需要明确的因变量列（y），当前请求没有提供。",
            source={"side": "request", "field": "variable_mappings.y"},
            action="confirm_mapping",
            options=_column_options(tables, role="y"),
        )

    series, alignment_issue, series_checks = _build_series(
        x_mappings, y_mappings, group_map, tables, fit_options
    )
    checks.extend(series_checks)
    if alignment_issue:
        _block(
            checks,
            blocking,
            dimension="alignment",
            item="align_by",
            item_label="行对齐",
            code=FIT_ALIGNMENT_UNKNOWN,
            message=alignment_issue["message"],
            source={"side": "request", "field": "fit_options.align_by"},
            action="confirm_alignment",
            options=alignment_issue.get("options") or [],
        )

    for mapping in [*x_mappings, *y_mappings, *([group_map] if group_map else [])]:
        _mapping_checks(
            checks,
            blocking,
            confirmations,
            mapping=mapping,
            tables=tables,
            records=records,
            broker=broker,
            warnings=warnings,
        )

    _raw_observation_checks(
        checks,
        blocking,
        series=series,
        tables=tables,
        records=records,
        x_mappings=x_mappings,
        y_mappings=y_mappings,
    )

    _model_checks(checks, blocking, model=model, series=series)

    target_units, unit_plan, unit_checks = _unit_plan(
        x_mappings=x_mappings,
        y_mappings=y_mappings,
        series=series,
        fit_options=fit_options,
        unit_conversions=request.unit_conversions,
        confirmations=confirmations,
        blocking=blocking,
    )
    checks.extend(unit_checks)

    explicit_group_by = str(fit_options.get("group_by") or "").strip() or (
        group_map.column_name if group_map else ""
    )
    _, initial_confirmations = _data_condition_checks(
        tables=tables,
        series=series,
        mappings=mappings,
        fit_quantities=_fit_quantities(x_mappings, group_map),
        group_by=explicit_group_by,
        blocking=[],
        data_context=data_context,
    )
    _, initial_cross_confirmations = _cross_source_condition_checks(
        series=series,
        tables=tables,
        mappings=mappings,
        fit_quantities=_fit_quantities(x_mappings, group_map),
        group_by=explicit_group_by,
        blocking=[],
    )
    _merge_confirmations(initial_confirmations, initial_cross_confirmations)
    # A varying condition makes a single pooled curve unsafe. The preflight
    # proposes one grouping column from the actual varying columns (rather than
    # silently picking one) and the user still has to confirm it; another column
    # can be chosen by resubmitting with `fit_options.group_by`.
    group_by = explicit_group_by or _proposed_group_by(initial_confirmations)
    condition_checks, condition_confirmations = _data_condition_checks(
        tables=tables,
        series=series,
        mappings=mappings,
        fit_quantities=_fit_quantities(x_mappings, group_map),
        group_by=group_by,
        blocking=blocking,
        data_context=data_context,
    )
    cross_checks, cross_confirmations = _cross_source_condition_checks(
        series=series,
        tables=tables,
        mappings=mappings,
        fit_quantities=_fit_quantities(x_mappings, group_map),
        group_by=group_by,
        blocking=blocking,
    )
    _merge_confirmations(condition_confirmations, cross_confirmations)
    condition_checks.extend(cross_checks)
    checks.extend(condition_checks)
    _merge_confirmations(confirmations, condition_confirmations)
    _merge_confirmations(confirmations, initial_confirmations)
    _apply_group_column(series, tables, group_by)
    _convert_series_units(series, unit_plan)
    grouping, grouping_issues, grouping_checks = _grouping_plan(
        series=series,
        tables=tables,
        mappings=mappings,
        group_by=group_by,
        confirmations=confirmations,
        blocking=blocking,
        fit_quantities=_fit_quantities(x_mappings, group_map),
        proposed=bool(group_by and not explicit_group_by),
    )
    checks.extend(grouping_checks)

    comparability, comparability_warnings = _comparability_report(
        tables=tables,
        mappings=mappings,
        records=records,
        context=context,
        broker=broker,
        analyses=analyses,
        data_context=data_context,
        conversions=request.unit_conversions,
        fit_mode=_fit_mode(series, grouping),
        paper_is_source=paper_as_fit_source or not series,
        checks=checks,
        blocking=blocking,
        confirmations=confirmations,
    )
    warnings.extend(comparability_warnings)

    fit_range = _fit_range_report(series, fit_options, confirmations)
    if fit_range.get("invalid"):
        _block(
            checks,
            blocking,
            dimension="fit_range",
            item="fit_range",
            item_label="拟合范围",
            code=FIT_CONDITION_INCOMPATIBLE,
            message=fit_range["invalid"],
            source={"side": "request", "field": "fit_options.fit_range"},
            action="provide_information",
        )
    elif fit_range.get("extrapolation"):
        checks.append(
            FitCheck(
                dimension="fit_range",
                item="fit_range",
                item_label="拟合范围",
                status="needs_confirmation",
                difference=(
                    f"请求范围 {fit_range.get('x_min')}–{fit_range.get('x_max')} "
                    f"超出观测范围 {fit_range.get('observed_min')}–"
                    f"{fit_range.get('observed_max')}。"
                ),
                impact="区间外属于外推；确认后才会按该范围拟合并写入限制。",
                action="confirm_fit_range",
                source={"side": "request", "field": "fit_options.fit_range"},
                confirmation_id=fit_range.get("confirmation_id"),
            )
        )
    elif fit_range.get("requested"):
        checks.append(
            FitCheck(
                dimension="fit_range",
                item="fit_range",
                item_label="拟合范围",
                status="match",
                difference=(
                    f"拟合范围 {fit_range.get('x_min')}–{fit_range.get('x_max')} "
                    "在观测范围内。"
                ),
                impact="不涉及外推。",
                source={"side": "request", "field": "fit_options.fit_range"},
            )
        )

    if grouping:
        for issue in grouping_issues:
            _block(
                checks,
                blocking,
                dimension="grouping",
                item=issue.get("item") or "grouping",
                item_label="分组方案",
                code=issue["code"],
                message=issue["message"],
                source={"side": "request", "field": "fit_options.group_by"},
                action="confirm_grouping",
                options=issue.get("options") or [],
            )

    fit_mode = _fit_mode(series, grouping)
    sources = _sources(
        request,
        series,
        tables,
        records,
        broker,
        paper_as_fit_source=paper_as_fit_source,
    )
    if not series and not blocking:
        _block(
            checks,
            blocking,
            dimension="raw_observations",
            item="raw_observations",
            item_label="原始观测",
            code=FIT_NO_RAW_OBSERVATIONS,
            message="没有可用于拟合的原始观测点；论文汇总值或已发表的拟合参数不能重新拟合。",
            source={"side": "paper" if records else "request"},
            action="provide_raw_data",
            options=_dataset_options(datasets.list(context.box_id)),
        )

    variables = _variables_report(x_mappings, y_mappings, group_map, target_units)
    request_snapshot = _request_snapshot(request, data_context)
    fingerprint_parts = _fingerprint_parts(
        context=context,
        request=request,
        mappings=mappings,
        tables=tables,
        records=records,
        fit_options=fit_options,
        data_context=data_context,
        fit_mode=fit_mode,
        grouping=grouping,
        fit_range=fit_range,
        unit_plan=unit_plan,
        model=model,
    )
    fingerprint = _digest(fingerprint_parts)
    preflight_id = new_id()
    blocking = _ensure_blocking_records(checks, blocking)
    if blocking:
        # A blocked fit cannot be confirmed into existence. Keep the checks for
        # audit, but do not offer a confirmation list the server would reject.
        confirmations = []
    fit_state = (
        "blocked"
        if blocking
        else "awaiting_confirmation"
        if confirmations
        else "confirmed"
    )
    summary, limitations = _summary_and_limitations(
        fit_state=fit_state,
        fit_mode=fit_mode,
        model=model,
        variables=variables,
        series=series,
        checks=checks,
        blocking=blocking,
        confirmations=confirmations,
        fit_range=fit_range,
        grouping=grouping,
        unit_plan=unit_plan,
    )
    evidence_ids = _evidence_ids(checks)
    next_actions = _next_actions(fit_state, blocking, confirmations)
    preflight = FitPreflight(
        preflight_id=preflight_id,
        box_id=context.box_id,
        fit_state=fit_state,
        fit_mode=fit_mode,
        model=model,
        sources=sources,
        variables=variables,
        checks=checks,
        confirmations_required=confirmations,
        blocking_reasons=blocking,
        warnings=list(dict.fromkeys(warnings)),
        next_actions=next_actions,
        fingerprint=fingerprint,
        fingerprint_parts=fingerprint_parts,
        comparability=comparability,
        request=request_snapshot,
        input_snapshot={
            "dataset_ids": [table.dataset.id for table in tables],
            "paper_ids": [record.paper_id for record in records if record.paper_id],
            "experiment_info_ids": [record.id for record in records],
            "dataset_versions": [
                _dataset_version(table) for table in tables
            ],
            "paper_versions": _paper_versions(records, broker),
            "experiment_versions": [
                _experiment_version(record) for record in records
            ],
        },
        fit_range=fit_range,
        grouping=grouping,
        unit_plan=unit_plan,
        summary=summary,
        limitations=limitations,
        evidence_ids=evidence_ids,
        mappings=mappings,
        tables=tables,
        records=records,
        series=series,
    )
    return preflight


# --- checks: mappings, units, model, raw observations ------------------------


def _mapping_checks(
    checks: list[FitCheck],
    blocking: list[dict[str, Any]],
    confirmations: list[dict[str, Any]],
    *,
    mapping: VariableMapping,
    tables: Sequence[DatasetTable],
    records: Sequence[ExperimentInfo],
    broker: EvidenceBroker,
    warnings: list[str],
) -> None:
    table = _table_for(tables, mapping.dataset_id)
    column = find_column(table.dataset, mapping.column_name)
    if column is None:
        return
    quantity = _quantity_from_text(
        mapping.standard_name or column.get("display_name") or column.get("name")
    ) or _normalize_key(mapping.standard_name or column.get("name"))
    label = label_for(quantity) if quantity else str(mapping.standard_name or column.get("name"))
    left = _dataset_side(table, column, value=column.get("name"), unit=column_unit(column))

    entry = None
    path = None
    evidence_ids: list[str] = []
    for record in records:
        found, _category, found_path = _find_paper_entry(record, mapping, column)
        if found is not None:
            entry, path = found, found_path
            evidence_ids = _valid_evidence(found.evidence_ids, broker, warnings)
            break
    right = _paper_entry_side(entry, path, evidence_ids)

    if entry is None:
        status = "not_reported"
        difference = "论文参考侧没有与该映射对应的变量。"
        impact = "变量含义无法用论文侧交叉核对；拟合只按数据列的当前名称解释。"
        action = "proceed"
    else:
        action = "proceed"
        left_q = _quantity_from_text(str(mapping.standard_name or "")) or _quantity_from_text(
            str(column.get("display_name") or column.get("name") or "")
        )
        right_q = _entry_quantity(entry)
        if left_q and right_q and left_q != right_q:
            status = "mismatch"
            difference = (
                f"数据列指向「{label_for(left_q)}」，论文变量指向"
                f"「{label_for(right_q)}」，不是同一测量对象。"
            )
            impact = "变量含义不同，不能作为同一个拟合变量合并。"
            action = "stop"
            _block(
                checks,
                blocking,
                check=FitCheck(
                    dimension="variable_meaning",
                    item=str(quantity or mapping.column_name),
                    item_label=label,
                    status="mismatch",
                    blocking=True,
                    left=left,
                    right=right,
                    source={"side": "both"},
                    difference=difference,
                    impact=impact,
                    action=action,
                    evidence_ids=evidence_ids,
                ),
                code=FIT_VARIABLE_MEANING_MISMATCH,
                message=f"{mapping.role} 映射的变量含义不同：{difference}",
                action="separate_analysis",
            )
            return
        if str(column.get("data_type") or "") not in ("number", "mixed") and _entry_quantity(entry):
            _block(
                checks,
                blocking,
                dimension="variable_meaning",
                item=str(quantity or mapping.column_name),
                item_label=label,
                code=FIT_VARIABLE_MEANING_MISMATCH,
                message=(
                    f"列「{column.get('name')}」不是数值列，不能作为拟合变量。"
                ),
                source=left,
                action="stop",
            )
            return
        status = "match"
        difference = f"数据列「{column.get('name')}」与论文「{entry.name}」均表示 {label}。"
        impact = "变量含义一致，可继续核对单位与条件。"

    checks.append(
        FitCheck(
            dimension="variable_meaning",
            item=str(quantity or mapping.column_name),
            item_label=label,
            status=status,
            left=left,
            right=right,
            source={"side": "both" if entry else "dataset", "dataset_id": mapping.dataset_id},
            difference=difference,
            impact=impact,
            action=action,
            evidence_ids=evidence_ids,
        )
    )
    if mapping.review_status != ReviewStatus.CONFIRMED.value:
        confirmation_id = _require(
            confirmations,
            CONFIRM_MAPPING,
            field="variable_mappings",
            prompt=(
                f"确认「{mapping.column_name}」作为 {mapping.role} 变量"
                + (f"（对应论文变量 {entry.name}）" if entry else "")
                + "；未确认的映射只作为本次拟合输入，不作为已确认事实。"
            ),
            reason="变量映射尚未经用户确认",
            options=[
                {
                    "kind": "mapping",
                    "role": mapping.role,
                    "dataset_id": mapping.dataset_id,
                    "column_name": mapping.column_name,
                    "standard_name": mapping.standard_name,
                    "paper_variable_name": mapping.paper_variable_name,
                }
            ],
        )
        checks[-1].confirmation_id = confirmation_id


def _raw_observation_checks(
    checks: list[FitCheck],
    blocking: list[dict[str, Any]],
    *,
    series: Sequence[_Series],
    tables: Sequence[DatasetTable],
    records: Sequence[ExperimentInfo],
    x_mappings: Sequence[VariableMapping],
    y_mappings: Sequence[VariableMapping],
) -> None:
    total = sum(len(item.points) for item in series)
    for mapping in [*x_mappings, *y_mappings]:
        table = _table_for(tables, mapping.dataset_id)
        column = find_column(table.dataset, mapping.column_name)
        if column is None:
            continue
        if _SUMMARY_COLUMN_RE.search(str(column.get("name") or "")) or _SUMMARY_COLUMN_RE.search(
            str(column.get("display_name") or "")
        ):
            _block(
                checks,
                blocking,
                dimension="raw_observations",
                item=str(column.get("name")),
                item_label="原始观测",
                code=FIT_SOURCE_IS_SUMMARY,
                message=(
                    f"列「{column.get('name')}」看起来是拟合参数或汇总统计，"
                    "不是原始观测点，不能用来重新拟合。"
                ),
                source=_dataset_side(table, column, value=column.get("name"), unit=column_unit(column)),
                action="provide_raw_data",
            )
    if series and total < MIN_POINTS_FOR_FIT:
        _block(
            checks,
            blocking,
            dimension="raw_observations",
            item="points",
            item_label="原始观测",
            code=FIT_NO_RAW_OBSERVATIONS,
            message=(
                f"拟合至少需要 {MIN_POINTS_FOR_FIT} 个成对有效观测点，当前只有 {total} 个。"
            ),
            source={"side": "dataset", "dataset_id": series[0].dataset_id},
            action="provide_raw_data",
        )
    if not series and not any(
        item.get("code") in (FIT_NO_RAW_OBSERVATIONS, FIT_SOURCE_IS_SUMMARY) for item in blocking
    ):
        reported = [
            item
            for record in records
            for item in _reported_parameters(record)
        ]
        message = (
            "请求没有提供任何数据集，只有论文或实验卡片；其中报告的是汇总值、"
            "速率常数或拟合优度，没有模型所需的原始观测点，不能重新拟合。"
            if records
            else "请求没有提供可用于拟合的数据集或原始观测点。"
        )
        _block(
            checks,
            blocking,
            dimension="raw_observations",
            item="raw_observations",
            item_label="原始观测",
            code=FIT_NO_RAW_OBSERVATIONS,
            message=message,
            source={"side": "paper" if records else "request"},
            action="provide_raw_data",
            details={"reported_parameters": reported},
        )
    checks.append(
        FitCheck(
            dimension="raw_observations",
            item="points",
            item_label="原始观测",
            status="match" if total >= MIN_POINTS_FOR_FIT else "mismatch",
            left={
                "side": "dataset",
                "dataset_ids": [item.dataset_id for item in series],
                "paired_points": total,
                "sources": [
                    {
                        "dataset_id": item.dataset_id,
                        "dataset_name": item.dataset_name,
                        "points": len(item.points),
                    }
                    for item in series
                ],
            },
            right={
                "side": "paper",
                "experiment_info_ids": [record.id for record in records],
                "raw_observation_count": 0 if records else None,
                "reported_parameters": [
                    item for record in records for item in _reported_parameters(record)
                ],
            },
            source={"side": "dataset" if series else "request"},
            difference=(
                f"读取到 {total} 组成对原始观测点；拟合只使用数据行，不使用论文汇总参数。"
                if series
                else "没有读取到原始观测行。"
            ),
            impact=(
                "原始观测点充足，可继续核对单位与条件。"
                if total >= MIN_POINTS_FOR_FIT
                else "缺少模型所需的原始观测点，不能拟合。"
            ),
            action="proceed" if total >= MIN_POINTS_FOR_FIT else "provide_raw_data",
            blocking=total < MIN_POINTS_FOR_FIT,
        )
    )


def _model_checks(
    checks: list[FitCheck],
    blocking: list[dict[str, Any]],
    *,
    model: dict[str, Any],
    series: Sequence[_Series],
) -> None:
    x_values = [point[0] for item in series for point in item.points]
    distinct = len(set(x_values))
    status = "match"
    difference = f"请求模型：{model['label']}（{model['formula']}）。"
    impact = model["applicability"]
    action = "proceed"
    if not model.get("supported"):
        status = "mismatch"
        action = "stop"
        difference = f"请求的模型「{model['name']}」尚未实现。"
        impact = "当前只有线性最小二乘拟合；不能用其他模型的名称替代。"
        _block(
            checks,
            blocking,
            dimension="model",
            item="model",
            item_label="拟合模型",
            code=FIT_MODEL_UNSUPPORTED,
            message=difference,
            source={"side": "request"},
            action="provide_information",
            options=[
                {"kind": "model", "value": name, "label": spec["label"]}
                for name, spec in SUPPORTED_MODELS.items()
                if spec.get("supported")
            ],
        )
    elif series and distinct < 2:
        status = "mismatch"
        action = "stop"
        difference = "自变量在全部原始观测中只有一个取值，无法拟合斜率。"
        impact = "模型需要自变量至少有两个不同取值。"
        _block(
            checks,
            blocking,
            dimension="model",
            item="model",
            item_label="拟合模型",
            code=FIT_NO_RAW_OBSERVATIONS,
            message=difference,
            source={"side": "dataset"},
            action="provide_information",
        )
    checks.append(
        FitCheck(
            dimension="model",
            item="model",
            item_label="拟合模型",
            status=status,
            difference=difference + (f"当前 x 有 {distinct} 个不同取值。" if series else ""),
            impact=impact,
            action=action,
            source={"side": "request"},
        )
    )


def _unit_plan(
    *,
    x_mappings: Sequence[VariableMapping],
    y_mappings: Sequence[VariableMapping],
    series: Sequence[_Series],
    fit_options: dict[str, Any],
    unit_conversions: Sequence[dict[str, Any]] = (),
    confirmations: list[dict[str, Any]],
    blocking: list[dict[str, Any]],
) -> tuple[dict[str, str | None], dict[str, Any], list[FitCheck]]:
    checks: list[FitCheck] = []
    targets = fit_options.get("target_units") or {}
    target_x = str(targets.get("x") or fit_options.get("x_unit") or "").strip() or None
    target_y = str(targets.get("y") or fit_options.get("y_unit") or "").strip() or None
    conversion_entries: list[dict[str, Any]] = []

    for role, mappings in (("x", x_mappings), ("y", y_mappings)):
        if not mappings:
            continue
        target = target_x if role == "x" else target_y
        if target is None:
            target = _requested_target_unit(unit_conversions, mappings)
        if target is None:
            target = next((item.dataset_unit for item in mappings if item.dataset_unit), None)
            if role == "x":
                target_x = target
            else:
                target_y = target
        else:
            if role == "x":
                target_x = target
            else:
                target_y = target
        if target and not is_known(target):
            _block(
                checks,
                blocking,
                dimension="unit",
                item=role,
                item_label="单位",
                code=FIT_UNIT_UNKNOWN,
                message=f"目标单位「{target}」不在受控换算表内，无法确认量纲。",
                source={"side": "request", "field": "fit_options.target_units"},
                action="provide_information",
            )
        for mapping in mappings:
            unit = mapping.dataset_unit
            table_label = f"{mapping.dataset_id} · {mapping.column_name}"
            if not unit:
                _block(
                    checks,
                    blocking,
                    dimension="unit",
                    item=role,
                    item_label="单位",
                    code=FIT_UNIT_UNKNOWN,
                    message=f"「{table_label}」没有记录可识别的单位。",
                    source={
                        "side": "dataset",
                        "dataset_id": mapping.dataset_id,
                        "field": mapping.column_name,
                    },
                    action="provide_information",
                )
                continue
            if not is_known(unit):
                _block(
                    checks,
                    blocking,
                    dimension="unit",
                    item=role,
                    item_label="单位",
                    code=FIT_UNIT_UNKNOWN,
                    message=f"「{table_label}」的单位「{unit}」不在受控换算表内，语义无法确认。",
                    source={
                        "side": "dataset",
                        "dataset_id": mapping.dataset_id,
                        "field": mapping.column_name,
                    },
                    action="provide_information",
                )
                continue
            if not target:
                target = unit
                if role == "x":
                    target_x = target
                else:
                    target_y = target
            if same_unit(unit, target):
                checks.append(
                    FitCheck(
                        dimension="unit",
                        item=role,
                        item_label="单位",
                        status="match",
                        difference=f"{role} 使用单位 {unit}，无需换算。",
                        impact="单位一致，可按同一数量级拟合。",
                        source={
                            "side": "dataset",
                            "dataset_id": mapping.dataset_id,
                            "field": mapping.column_name,
                        },
                    )
                )
                continue
            rule = conversion_rule(unit, target)
            if rule is None:
                _block(
                    checks,
                    blocking,
                    dimension="unit",
                    item=role,
                    item_label="单位",
                    code=FIT_UNIT_INCOMPATIBLE,
                    message=(
                        f"{role} 单位 {unit} 与目标单位 {target} 之间没有受控换算规则，"
                        "不能合并拟合。"
                    ),
                    source={
                        "side": "dataset",
                        "dataset_id": mapping.dataset_id,
                        "field": mapping.column_name,
                    },
                    action="separate_analysis",
                )
                continue
            conversion = {
                **rule.to_dict(),
                "role": role,
                "dataset_id": mapping.dataset_id,
                "column_name": mapping.column_name,
                "from_unit": unit,
                "to_unit": target,
                "applied": False,
            }
            conversion_entries.append(conversion)
            confirmation_id = _require(
                confirmations,
                CONFIRM_CONVERSION,
                field="fit_options.target_units",
                prompt=(
                    f"确认把 {role} 从 {unit} 换算为 {target}：{rule.formula}。"
                ),
                reason="单位不同，必须先确认换算规则",
                options=[
                    {
                        "kind": "conversion",
                        "role": role,
                        "dataset_id": mapping.dataset_id,
                        "column_name": mapping.column_name,
                        "from_unit": unit,
                        "to_unit": target,
                        "formula": rule.formula,
                        "rule_id": rule.rule_id,
                    }
                ],
            )
            checks.append(
                FitCheck(
                    dimension="unit",
                    item=role,
                    item_label="单位",
                    status="conversion_required",
                    difference=(
                        f"{role} 单位不同（{unit} → {target}），可按规则换算：{rule.formula}。"
                    ),
                    impact="换算未获确认前，不能把换算值用于拟合。",
                    action="confirm_conversion",
                    source={
                        "side": "dataset",
                        "dataset_id": mapping.dataset_id,
                        "field": mapping.column_name,
                    },
                    conversion=conversion,
                    confirmation_id=confirmation_id,
                )
            )

    # A series whose unit differs from the target needs a plan entry too.
    for item in series:
        for role, unit, column in (
            ("x", item.x_unit, item.x_column),
            ("y", item.y_unit, item.y_column),
        ):
            target = target_x if role == "x" else target_y
            if not target or not unit or same_unit(unit, target):
                continue
            if any(
                entry["role"] == role
                and entry["dataset_id"] == item.dataset_id
                and entry["column_name"] == column
                for entry in conversion_entries
            ):
                continue
            rule = conversion_rule(unit, target)
            if rule is None:
                continue
            conversion_entries.append(
                {
                    **rule.to_dict(),
                    "role": role,
                    "dataset_id": item.dataset_id,
                    "column_name": column,
                    "from_unit": unit,
                    "to_unit": target,
                    "applied": False,
                }
            )
            _require(
                confirmations,
                CONFIRM_CONVERSION,
                field="fit_options.target_units",
                prompt=f"确认把 {role} 从 {unit} 换算为 {target}：{rule.formula}。",
                reason="单位不同，必须先确认换算规则",
                options=[
                    {
                        "kind": "conversion",
                        "role": role,
                        "dataset_id": item.dataset_id,
                        "column_name": column,
                        "from_unit": unit,
                        "to_unit": target,
                        "formula": rule.formula,
                        "rule_id": rule.rule_id,
                    }
                ],
            )

    return (
        {"x": target_x, "y": target_y},
        {"target_units": {"x": target_x, "y": target_y}, "conversions": conversion_entries},
        checks,
    )


# --- conditions and grouping -------------------------------------------------


def _data_condition_checks(
    *,
    tables: Sequence[DatasetTable],
    series: Sequence[_Series],
    mappings: Sequence[VariableMapping],
    fit_quantities: set[str],
    group_by: str,
    blocking: list[dict[str, Any]],
    data_context: dict[str, Any] | None = None,
) -> tuple[list[FitCheck], list[dict[str, Any]]]:
    checks: list[FitCheck] = []
    confirmations: list[dict[str, Any]] = []
    mapped = {(item.dataset_id, item.column_name) for item in mappings}
    used_datasets = {item.dataset_id for item in series}

    for table in tables:
        if table.dataset.id not in used_datasets:
            continue
        for column in table.dataset.columns:
            if (table.dataset.id, str(column.get("name"))) in mapped:
                continue
            if not _is_condition_column(column):
                continue
            quantity = _quantity_from_text(
                str(column.get("display_name") or column.get("name") or "")
            ) or _normalize_key(str(column.get("display_name") or column.get("name") or ""))
            if not quantity or quantity in fit_quantities:
                continue
            values = _column_values(table, column)
            if not values:
                continue
            label = label_for(quantity) if quantity else str(column.get("name"))
            source = {
                "side": "dataset",
                "source_type": "dataset_column",
                "dataset_id": table.dataset.id,
                "field": str(column.get("name")),
                "unit": column_unit(column),
            }
            if len(values) == 1:
                checks.append(
                    FitCheck(
                        dimension="experimental_conditions",
                        item=quantity,
                        item_label=label,
                        status="match",
                        difference=f"数据内{label}恒定（{values[0]}）。",
                        impact="固定条件，可作为拟合的共同背景。",
                        source=source,
                    )
                )
                continue
            if group_by and str(column.get("name")) == group_by:
                checks.append(
                    FitCheck(
                        dimension="grouping",
                        item=quantity,
                        item_label=label,
                        status="match",
                        difference=f"已选择「{column.get('name')}」作为分组列，各组分别拟合。",
                        impact="分组条件不会被合并成一条曲线。",
                        action="proceed",
                        source=source,
                    )
                )
                continue
            if group_by:
                varying = _varies_within_groups(
                    table, column, group_by
                )
                if varying:
                    _block(
                        checks,
                        blocking,
                        dimension="experimental_conditions",
                        item=quantity,
                        item_label=label,
                        code=FIT_CONDITION_INCOMPATIBLE,
                        message=(
                            f"按「{group_by}」分组后，{label}仍在变化，单列分组不足以消除混杂。"
                        ),
                        source=source,
                        action="separate_analysis",
                    )
                else:
                    checks.append(
                        FitCheck(
                            dimension="experimental_conditions",
                            item=quantity,
                            item_label=label,
                            status="match",
                            difference=f"按「{group_by}」分组后，{label}在每组内恒定。",
                            impact="分组内条件一致，可分别拟合。",
                            source=source,
                        )
                    )
                continue
            confirmation_id = _require(
                confirmations,
                CONFIRM_GROUPING,
                field="fit_options.group_by",
                prompt=(
                    f"数据内{label}存在多个取值（{_values_text(values)}）。"
                    "请选择分组列按条件分别拟合，或改为分开分析。"
                ),
                reason="条件变化不能悄悄合并为一条拟合曲线",
                options=[
                    {
                        "kind": "column",
                        "dataset_id": table.dataset.id,
                        "column_name": column.get("name"),
                        "data_type": column.get("data_type"),
                        "label": str(column.get("display_name") or column.get("name")),
                    }
                ],
            )
            checks.append(
                FitCheck(
                    dimension="experimental_conditions",
                    item=quantity,
                    item_label=label,
                    status="needs_confirmation",
                    difference=(
                        f"数据内{label}有多个取值（{_values_text(values)}）。"
                    ),
                    impact="不同条件下的点不能合成一条曲线；需要分组或分别拟合。",
                    action="confirm_grouping",
                    source=source,
                    confirmation_id=confirmation_id,
                )
            )

    data_context = data_context or {}
    for raw in data_context.get("conditions") or []:
        if not isinstance(raw, dict):
            continue
        quantity = _quantity_from_text(str(raw.get("name") or raw.get("field") or ""))
        if not quantity:
            quantity = _normalize_key(str(raw.get("name") or raw.get("field") or ""))
        if not quantity or quantity in fit_quantities:
            continue
        values = _condition_values_from_context(raw)
        if not values:
            continue
        label = label_for(quantity) if quantity else str(raw.get("name") or quantity)
        source = {
            "side": "dataset",
            "source_type": "data_context",
            "field": str(raw.get("source") or raw.get("name") or quantity),
            "value": raw.get("raw_value"),
            "unit": raw.get("unit"),
        }
        if len(values) == 1:
            checks.append(
                FitCheck(
                    dimension="experimental_conditions",
                    item=quantity,
                    item_label=label,
                    status="match",
                    difference=f"数据上下文中的{label}恒定（{_values_text(values)}）。",
                    impact="固定条件，可作为拟合的共同背景。",
                    source=source,
                )
            )
            continue
        if group_by:
            checks.append(
                FitCheck(
                    dimension="experimental_conditions",
                    item=quantity,
                    item_label=label,
                    status="needs_confirmation",
                    difference=(
                        f"数据上下文中的{label}有多个取值（{_values_text(values)}），"
                        f"将按「{group_by}」分组。"
                    ),
                    impact="分组后每组使用自己的条件；无法从上下文确认组内是否恒定。",
                    action="confirm_grouping",
                    source=source,
                    confirmation_id=CONFIRM_GROUPING,
                )
            )
            continue
        _block(
            checks,
            blocking,
            dimension="experimental_conditions",
            item=quantity,
            item_label=label,
            code=FIT_CONDITION_INCOMPATIBLE,
            message=(
                f"数据上下文中的{label}有多个取值（{_values_text(values)}），"
                "但没有可用于分组的列；无法确认这些条件差异能被分组消除。"
            ),
            source=source,
            action="separate_analysis",
        )

    methods = data_context.get("method") or data_context.get("methods")
    if not methods:
        checks.append(
            FitCheck(
                dimension="measurement_method",
                item="method",
                item_label="测量方法",
                status="not_reported",
                difference="数据侧未提供测量方法或仪器说明。",
                impact=(
                    "单项数据拟合仍可进行，但无法确认与论文或另一来源的方法一致，"
                    "结果不能与外部报告值直接合并。"
                ),
                action="provide_information",
                source={"side": "dataset", "source_type": "data_context"},
            )
        )
    return checks, confirmations


def _cross_source_condition_checks(
    *,
    series: Sequence[_Series],
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    fit_quantities: set[str],
    group_by: str,
    blocking: list[dict[str, Any]],
) -> tuple[list[FitCheck], list[dict[str, Any]]]:
    """Compare the same control condition across two or more fit sources.

    A single source's constant condition is a shared background; two sources with
    different values are a confounder, not a longer dataset. Only a group column
    that exists in every source can make those values fit-able separately.
    """

    checks: list[FitCheck] = []
    confirmations: list[dict[str, Any]] = []
    used = {item.dataset_id for item in series}
    if len(used) < 2:
        return checks, confirmations
    used_tables = [table for table in tables if table.dataset.id in used]
    mapped = {(item.dataset_id, item.column_name) for item in mappings}
    by_quantity: dict[str, dict[str, tuple[dict[str, Any], list[Any]]]] = {}
    for table in used_tables:
        for column in table.dataset.columns:
            if (table.dataset.id, str(column.get("name"))) in mapped:
                continue
            if not _is_condition_column(column):
                continue
            quantity = _quantity_from_text(
                str(column.get("display_name") or column.get("name") or "")
            ) or _normalize_key(str(column.get("display_name") or column.get("name") or ""))
            if not quantity or quantity in fit_quantities or quantity == _normalize_key(group_by):
                continue
            values = _column_values(table, column)
            if not values:
                continue
            by_quantity.setdefault(quantity, {})[table.dataset.id] = (column, values)

    for quantity, sides in sorted(by_quantity.items()):
        label = label_for(quantity) if quantity else quantity
        if len(sides) < len(used_tables):
            missing = [
                table for table in used_tables if table.dataset.id not in sides
            ]
            if quantity in CONDITION_QUANTITIES or _CONDITION_TEXT_RE.search(
                str(quantity)
            ):
                _block(
                    checks,
                    blocking,
                    dimension="experimental_conditions",
                    item=quantity,
                    item_label=label,
                    code=FIT_CONDITION_INCOMPATIBLE,
                    message=(
                        f"数据集「{missing[0].dataset.name}」没有报告{label}，"
                        "无法确认各来源在同一条件下。"
                    ),
                    source={"side": "dataset", "dataset_id": missing[0].dataset.id},
                    action="provide_information",
                )
            continue
        if len(sides) < 2:
            continue
        value_sets = {frozenset(_value_keys(values)) for _column, values in sides.values()}
        if len(value_sets) == 1:
            checks.append(
                FitCheck(
                    dimension="experimental_conditions",
                    item=quantity,
                    item_label=label,
                    status="match",
                    difference="各来源的" + label + "一致（" + _values_text(next(iter(sides.values()))[1]) + "）。",
                    impact="条件一致，可按同一背景合并数据行。",
                    source={"side": "dataset", "dataset_ids": list(sides)},
                )
            )
            continue
        if group_by:
            groups_present = all(
                find_column(table.dataset, group_by) is not None for table in used_tables
            )
            if groups_present:
                conflict = _group_condition_conflict(
                    used_tables, sides, group_by
                )
                if conflict:
                    _block(
                        checks,
                        blocking,
                        dimension="experimental_conditions",
                        item=quantity,
                        item_label=label,
                        code=FIT_CONDITION_INCOMPATIBLE,
                        message=(
                            f"分组「{conflict}」在不同来源中的{label}仍不一致，"
                            "不能把同名组当作同一条件合并。"
                        ),
                        source={"side": "dataset", "dataset_ids": list(sides)},
                        action="separate_analysis",
                    )
                    continue
                checks.append(
                    FitCheck(
                        dimension="experimental_conditions",
                        item=quantity,
                        item_label=label,
                        status="match",
                        difference=(
                            f"各来源的{label}不同，但已按「{group_by}」分组，"
                            "组内分别拟合。"
                        ),
                        impact="组间条件差异由分组保留，没有合并成一条曲线。",
                        source={"side": "dataset", "dataset_ids": list(sides)},
                    )
                )
                continue
            _block(
                checks,
                blocking,
                dimension="experimental_conditions",
                item=quantity,
                item_label=label,
                code=FIT_CONDITION_INCOMPATIBLE,
                message=f"各来源的{label}不同，但并非所有来源都有分组列「{group_by}」。",
                source={"side": "dataset", "dataset_ids": list(sides)},
                action="confirm_grouping",
                options=_column_options(used_tables, role="group"),
            )
            continue
        options = _common_group_options(used_tables, mapped)
        if not options:
            _block(
                checks,
                blocking,
                dimension="experimental_conditions",
                item=quantity,
                item_label=label,
                code=FIT_CONDITION_INCOMPATIBLE,
                message=(
                    f"各来源的{label}不同，且没有各来源共有的分组列，"
                    "无法按条件分别拟合。"
                ),
                source={"side": "dataset", "dataset_ids": list(sides)},
                action="separate_analysis",
            )
            continue
        confirmation_id = _require(
            confirmations,
            CONFIRM_GROUPING,
            field="fit_options.group_by",
            prompt=(
                f"各来源的{label}不同（"
                + "；".join(
                    f"{_dataset_name(used_tables, dataset_id)}={_values_text(values)}"
                    for dataset_id, (_column, values) in sides.items()
                )
                + "）。请选择分组列分别拟合，或改为分开分析。"
            ),
            reason="跨来源条件差异不能悄悄合并",
            options=options,
        )
        checks.append(
            FitCheck(
                dimension="experimental_conditions",
                item=quantity,
                item_label=label,
                status="needs_confirmation",
                difference=f"各来源的{label}不同。",
                impact="不同条件的来源不能合成一条曲线；需要分组或分别拟合。",
                action="confirm_grouping",
                source={"side": "dataset", "dataset_ids": list(sides)},
                confirmation_id=confirmation_id,
            )
        )
    return checks, confirmations


def _group_condition_conflict(
    tables: Sequence[DatasetTable],
    sides: dict[str, tuple[dict[str, Any], list[Any]]],
    group_by: str,
) -> str | None:
    per_group: dict[str, set[str]] = {}
    for dataset_id, (column, _values) in sides.items():
        table = _table_for(tables, dataset_id)
        condition_column = str(column.get("name"))
        for row in table.rows:
            group = str(row.get(group_by, "")).strip()
            condition = str(row.get(condition_column, "")).strip()
            if not group or not condition:
                continue
            per_group.setdefault(group, set()).add(condition)
    for group, values in per_group.items():
        if len(values) > 1:
            return group
    return None


def _value_keys(values: Sequence[Any]) -> list[str]:
    return [str(value).strip().lower() for value in values]


def _dataset_name(tables: Sequence[DatasetTable], dataset_id: str) -> str:
    for table in tables:
        if table.dataset.id == dataset_id:
            return table.dataset.name
    return dataset_id


def _common_group_options(
    tables: Sequence[DatasetTable], mapped: set[tuple[str, str]]
) -> list[dict[str, Any]]:
    if not tables:
        return []
    names = {str(column.get("name")) for column in tables[0].dataset.columns}
    for table in tables[1:]:
        names &= {str(column.get("name")) for column in table.dataset.columns}
    out: list[dict[str, Any]] = []
    for name in sorted(names):
        if any((table.dataset.id, name) in mapped for table in tables):
            continue
        column = next(
            (
                item
                for item in tables[0].dataset.columns
                if str(item.get("name")) == name
            ),
            {},
        )
        out.append(
            {
                "kind": "column",
                "dataset_id": tables[0].dataset.id,
                "column_name": name,
                "data_type": column.get("data_type"),
                "label": name,
            }
        )
    return out


def _proposed_group_by(confirmations: Sequence[dict[str, Any]]) -> str:
    item = next(
        (entry for entry in confirmations if entry.get("id") == CONFIRM_GROUPING),
        None,
    )
    if not item:
        return ""
    columns = [
        option
        for option in item.get("options") or []
        if option.get("kind") == "column" and option.get("column_name")
    ]
    preferred = [
        option
        for option in columns
        if option.get("data_type") in ("category", "datetime")
    ]
    chosen = (preferred or columns)[0] if (preferred or columns) else None
    return str(chosen["column_name"]) if chosen else ""


def _grouping_plan(
    *,
    series: Sequence[_Series],
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    group_by: str,
    confirmations: list[dict[str, Any]],
    blocking: list[dict[str, Any]],
    fit_quantities: set[str],
    proposed: bool = False,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[FitCheck]]:
    checks: list[FitCheck] = []
    issues: list[dict[str, Any]] = []
    if not group_by:
        return None, issues, checks

    levels_by_source: dict[str, list[str]] = {}
    counts: dict[str, int] = {}
    for item in series:
        table = _table_for(tables, item.dataset_id)
        column = find_column(table.dataset, group_by)
        if column is None:
            issues.append(
                {
                    "code": FIT_GROUPING_REQUIRED,
                    "message": f"数据集「{table.dataset.name}」中找不到分组列「{group_by}」。",
                    "options": _column_options(tables, role="group"),
                }
            )
            continue
        levels = [
            str(group)
            for _x, _y, group in item.points
            if group is not None and str(group).strip()
        ]
        levels_by_source[item.dataset_id] = list(dict.fromkeys(levels))
        for level in levels:
            counts[level] = counts.get(level, 0) + 1
    missing_labels = sum(
        1
        for item in series
        for _x, _y, group in item.points
        if group is None or not str(group).strip()
    )
    if missing_labels:
        issues.append(
            {
                "code": FIT_GROUP_TOO_SMALL,
                "message": (
                    f"有 {missing_labels} 行缺少分组列「{group_by}」的值，"
                    "无法确定所属组；请补齐或改为分开拟合。"
                ),
                "item": group_by,
            }
        )
    for level, count in counts.items():
        if count < MIN_POINTS_FOR_FIT:
            issues.append(
                {
                    "code": FIT_GROUP_TOO_SMALL,
                    "message": (
                        f"分组「{level}」只有 {count} 行；每组至少需要 "
                        f"{MIN_POINTS_FOR_FIT} 个有效观测点才能单独拟合。"
                    ),
                    "item": level,
                }
            )
    levels = sorted(counts)
    if len(levels) < 2:
        issues.append(
            {
                "code": FIT_GROUPING_REQUIRED,
                "message": f"分组列「{group_by}」只有一个取值，无法分组拟合。",
                "options": _column_options(tables, role="group"),
            }
        )
    grouping = {
        "column_name": group_by,
        "levels": levels,
        "levels_by_dataset": levels_by_source,
        "group_counts": counts,
        "source": "proposed" if proposed else "request",
    }
    confirmation_id = _require(
        confirmations,
        CONFIRM_GROUPING,
        field="fit_options.group_by",
        prompt=(
            ("预检查提议按" if proposed else "确认按")
            + f"「{group_by}」分组分别拟合，组别："
            + "、".join(levels)
            + "。"
        ),
        reason="分组方式必须由用户确认，组间数据不合并",
        options=[
            {
                "kind": "group",
                "column_name": group_by,
                "levels": levels,
                "proposed": proposed,
            }
        ],
    )
    checks.append(
        FitCheck(
            dimension="grouping",
            item=group_by,
            item_label="分组方案",
            status="needs_confirmation",
            difference=(
                f"将按「{group_by}」分成 {len(levels)} 组（" + "、".join(levels) + "）分别拟合。"
            ),
            impact="每组保留自己的斜率和样本量；不会输出跨组混合的单一斜率。",
            action="confirm_grouping",
            source={"side": "request", "field": "fit_options.group_by"},
            confirmation_id=confirmation_id,
        )
    )
    return grouping, issues, checks


def _comparability_report(
    *,
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    records: Sequence[ExperimentInfo],
    context: BoxContext,
    broker: EvidenceBroker,
    analyses: AnalysisStore | None,
    data_context: dict[str, Any],
    conversions: Sequence[dict[str, Any]],
    fit_mode: str,
    paper_is_source: bool,
    checks: list[FitCheck],
    blocking: list[dict[str, Any]],
    confirmations: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    if not records or not tables:
        return (
            {
                "comparability_status": "not_checked",
                "analysis_id": None,
                "checks": [],
                "note": "本次没有论文参考记录，未生成任务 5.4 的论文侧核对。",
            },
            warnings,
        )
    stored_id = _matching_comparability_id(analyses, context.box_id, tables, records)
    outcome = build_comparability(
        tables=tables,
        mappings=mappings,
        records=records,
        context=context,
        broker=broker,
        analyses=analyses,
        data_context=data_context,
        conversions=conversions,
    )
    warnings.extend(outcome.warnings)
    comp_checks = [item.to_dict() for item in outcome.checks]
    for item in outcome.checks:
        _fold_comparability_check(
            item,
            fit_mode=fit_mode,
            paper_is_source=paper_is_source,
            checks=checks,
            blocking=blocking,
            confirmations=confirmations,
        )
    return (
        {
            "comparability_status": outcome.status,
            "analysis_id": stored_id,
            "checks": comp_checks,
            "summary": outcome.summary,
            "notes": list(outcome.notes),
            "source": (
                "task 5.4 analysis_result + live re-check"
                if stored_id
                else "task 5.4 build_comparability (live)"
            ),
        },
        warnings,
    )


def _matching_comparability_id(
    analyses: AnalysisStore | None,
    box_id: str,
    tables: Sequence[DatasetTable],
    records: Sequence[ExperimentInfo],
) -> str | None:
    if analyses is None:
        return None
    dataset_ids = {table.dataset.id for table in tables}
    paper_ids = {record.paper_id for record in records if record.paper_id}
    experiment_ids = {record.id for record in records}
    for item in reversed(analyses.list(box_id)):
        if item.analysis_type != "comparability_check":
            continue
        if dataset_ids and not dataset_ids.issubset(set(item.dataset_ids)):
            continue
        if paper_ids and not paper_ids.issubset(set(item.paper_ids)):
            continue
        if experiment_ids and not experiment_ids.issubset(
            set(item.experiment_info_ids)
        ):
            continue
        return item.id
    return None


def _fold_comparability_check(
    item: ComparisonCheck,
    *,
    fit_mode: str,
    paper_is_source: bool,
    checks: list[FitCheck],
    blocking: list[dict[str, Any]],
    confirmations: list[dict[str, Any]],
) -> None:
    fit_check = FitCheck(
        dimension=item.dimension,
        item=item.item,
        item_label=item.item_label,
        status=item.status,
        blocking=bool(item.blocking and item.status != "match"),
        left=dict(item.left),
        right=dict(item.right),
        source={"side": "both", "ref": "task 5.4"},
        difference=item.difference,
        impact=item.impact,
        action=item.action,
        evidence_ids=list(item.evidence_ids),
        conversion=dict(item.conversion) if item.conversion else None,
    )
    if not paper_is_source:
        # The paper is a reference: its different pH or method does not make the
        # user's own raw rows unfit. It does mean the fit cannot be merged with the
        # paper's reported parameters, which the warning says.
        if item.dimension == "variable_meaning" and item.status in (
            "mismatch",
            "needs_confirmation",
        ):
            if item.status == "needs_confirmation":
                fit_check.blocking = False
                fit_check.confirmation_id = _require(
                    confirmations,
                    CONFIRM_MAPPING,
                    field="variable_mappings",
                    prompt="请确认数据列与论文变量的对应关系。",
                    reason="变量映射尚未经用户确认",
                    options=[],
                )
            checks.append(fit_check)
            return
        if item.status != "match":
            fit_check.blocking = False
            fit_check.impact = (
                fit_check.impact
                + "（论文仅作参考，本次拟合不合并论文侧汇总值。）"
            )
        checks.append(fit_check)
        return
    if item.status == "mismatch" and item.blocking:
        code = (
            FIT_METHOD_INCOMPATIBLE
            if item.dimension == "measurement_method"
            else FIT_CONDITION_INCOMPATIBLE
            if item.dimension == "experimental_conditions"
            else FIT_VARIABLE_MEANING_MISMATCH
            if item.dimension == "variable_meaning"
            else FIT_UNIT_INCOMPATIBLE
            if item.dimension == "unit"
            else FIT_CONDITION_INCOMPATIBLE
        )
        fit_check.blocking = True
        checks.append(fit_check)
        _block(
            checks,
            blocking,
            check=fit_check,
            code=code,
            message=f"{item.item_label}：{item.difference}",
            action="stop",
        )
        return
    if item.blocking and item.status in (
        "conversion_required",
        "needs_confirmation",
        "not_reported",
    ):
        # These rows stop a *merged comparison*, but a user can resolve them by
        # confirming a conversion, mapping or grouping; they are not hard blocks.
        fit_check.blocking = False
        confirmation_id = None
        if item.status == "conversion_required":
            confirmation_id = _require(
                confirmations,
                CONFIRM_CONVERSION,
                field="fit_options.target_units",
                prompt=f"{item.item_label}单位不同，请确认换算规则：{item.difference}",
                reason="合并拟合前必须确认单位换算",
                options=[item.conversion] if item.conversion else [],
            )
        else:
            confirmation_id = _require(
                confirmations,
                CONFIRM_GROUPING if "条件" in item.item_label else CONFIRM_MAPPING,
                field="fit_options.group_by",
                prompt=f"{item.item_label}需要确认：{item.difference}",
                reason="合并拟合前必须处理该项差异",
                options=[],
            )
        fit_check.confirmation_id = confirmation_id
    checks.append(fit_check)


# --- execution ---------------------------------------------------------------


def _execute_fit(
    preflight: FitPreflight,
    record: AnalysisResult,
    confirmation: dict[str, Any],
    *,
    request: TaskRequest,
    context: BoxContext,
    broker: EvidenceBroker,
    store: AnalysisStore | None,
    persist: bool,
    request_id: str | None = None,
    user_id: str | None = None,
) -> TaskResult:
    request_id = request_id or request.request_id
    try:
        _apply_confirmed_mappings(preflight, confirmation)
        points_by_group = _points_for_execution(preflight)
        fit_range = preflight.fit_range
        metrics: list[dict[str, Any]] = []
        fit_charts: list[ChartSpec] = []
        group_summaries: list[str] = []
        x_unit = preflight.unit_plan["target_units"]["x"]
        y_unit = preflight.unit_plan["target_units"]["y"]
        ratio_unit = _ratio_unit(y_unit, x_unit)
        fit_units = {
            "slope": ratio_unit,
            "intercept": y_unit,
            "standard_error_slope": ratio_unit,
            "residual_sd": y_unit,
            "r_squared": None,
            "pearson_r": None,
            "n": None,
        }
        for group, points in points_by_group.items():
            filtered = [
                point
                for point in points
                if _in_range(point[0], fit_range.get("x_min"), fit_range.get("x_max"))
            ]
            excluded = len(points) - len(filtered)
            if len(filtered) < MIN_POINTS_FOR_FIT:
                raise TaskError(
                    FIT_GROUP_TOO_SMALL,
                    details={
                        "group": group,
                        "points": len(filtered),
                        "required": MIN_POINTS_FOR_FIT,
                    },
                )
            xs = [point[0] for point in filtered]
            ys = [point[1] for point in filtered]
            fit = linear_fit(xs, ys)
            for name in (
                "slope",
                "intercept",
                "standard_error_slope",
                "r_squared",
                "pearson_r",
                "residual_sd",
                "n",
            ):
                item = {
                    "name": name,
                    "value": fit[name],
                    "unit": fit_units.get(name),
                    "dataset_ids": [source.dataset_id for source in preflight.series],
                    "group": group,
                    "model": MODEL_NAME,
                }
                metrics.append(item)
            x_label = preflight.variables["x"]["label"]
            y_label = preflight.variables["y"]["label"]
            dataset_ids = [source.dataset_id for source in preflight.series]
            dataset_names = "、".join(
                dict.fromkeys(source.dataset_name for source in preflight.series)
            )
            observed_label = dataset_names + (f" · {group}" if group else "")
            sources = [
                {
                    "source_type": "dataset",
                    "source_id": source.dataset_id,
                    "dataset_id": source.dataset_id,
                    "label": source.dataset_name,
                    "data_ref": next(
                        (
                            table.dataset.data_ref
                            for table in preflight.tables
                            if table.dataset.id == source.dataset_id
                        ),
                        None,
                    ),
                    "columns": [source.x_column, source.y_column],
                }
                for source in preflight.series
            ]
            fit_charts.append(
                ChartSpec(
                    chart_type="scatter_with_fit",
                    title=(
                        f"{y_label}（{y_unit or '单位未记录'}）– "
                        f"{x_label}（{x_unit or '单位未记录'}）"
                        f"{preflight.model['label']}"
                        + (f"（{group}）" if group else "")
                    ),
                    x_axis={
                        "name": x_label,
                        "label": x_label,
                        "field": preflight.variables["x"].get("column_name"),
                        "unit": x_unit,
                        "data_type": preflight.variables["x"].get("data_type"),
                        "role": "x",
                    },
                    y_axis={
                        "name": y_label,
                        "label": y_label,
                        "field": preflight.variables["y"].get("column_name"),
                        "unit": y_unit,
                        "data_type": preflight.variables["y"].get("data_type"),
                        "role": "y",
                    },
                    series=[
                        {
                            "label": observed_label,
                            "dataset_id": dataset_ids[0] if dataset_ids else None,
                            "dataset_ids": dataset_ids,
                            "source_type": "dataset",
                            "points": fit["fitted_points"],
                            "point_count": fit["n"],
                            "x_column": preflight.variables["x"].get("column_name"),
                            "y_column": preflight.variables["y"].get("column_name"),
                            "x_unit": x_unit,
                            "y_unit": y_unit,
                            "group": group,
                            "kind": "observed",
                            "observation_type": "raw_observations",
                            "excluded_by_fit_range": excluded,
                        },
                        {
                            "label": f"y = {fit['slope']}x + {fit['intercept']}",
                            "dataset_id": dataset_ids[0] if dataset_ids else None,
                            "dataset_ids": dataset_ids,
                            "kind": "fit",
                            "model": MODEL_NAME,
                            "equation": fit["model"],
                            "slope": fit["slope"],
                            "slope_unit": ratio_unit,
                            "intercept": fit["intercept"],
                            "intercept_unit": y_unit,
                            "r_squared": fit["r_squared"],
                            "n": fit["n"],
                            "x_unit": x_unit,
                            "y_unit": y_unit,
                            "group": group,
                            "fit_range": dict(fit_range),
                            "line": [
                                [fit["x_min"], fit["intercept"] + fit["slope"] * fit["x_min"]],
                                [fit["x_max"], fit["intercept"] + fit["slope"] * fit["x_max"]],
                            ],
                        },
                    ],
                    unit=y_unit,
                    data_ref=preflight.tables[0].dataset.data_ref if preflight.tables else None,
                    description=(
                        f"{preflight.model['label']}：使用范围内 {fit['n']} 个原始观测点"
                        f"（x 单位 {x_unit or '未记录'}，y 单位 {y_unit or '未记录'}）；"
                        f"拟合线只画在观测区间 {fit['x_min']}–{fit['x_max']} 内，不向区间外延伸。"
                    ),
                    data_range={
                        "x": [fit["x_min"], fit["x_max"]],
                        "y": [min(ys), max(ys)],
                        "x_unit": x_unit,
                        "y_unit": y_unit,
                    },
                    filters=[
                        {
                            "kind": "scope",
                            "dataset_ids": dataset_ids,
                            "rows": "全量数据行（非预览行）",
                        },
                        {
                            "kind": "fit_range",
                            "x_min": fit_range.get("x_min"),
                            "x_max": fit_range.get("x_max"),
                            "excluded_points": excluded,
                            "policy": "拟合只使用范围内点；范围外观测保留在原始数据图表中，不外推。",
                        },
                        *(
                            [
                                {
                                    "kind": "grouping",
                                    "column_name": preflight.grouping.get("column_name"),
                                    "levels": list(preflight.grouping.get("levels") or []),
                                    "group": group,
                                }
                            ]
                            if preflight.grouping
                            else []
                        ),
                    ],
                    missing_handling={
                        "policy": "缺失或非数值单元格在预检查时按行成对排除，不插补。",
                        "excluded_by_fit_range": excluded,
                    },
                    point_count=fit["n"],
                    sources=sources,
                    notes=[
                        "拟合线只在观测区间内绘制；范围外预测属于外推，未包含在图表或结论中。",
                        "观测点不剔除异常值；范围外点见同名的原始观测图表。",
                    ],
                )
            )
            group_summaries.append(
                (f"{group}：" if group else "")
                + f"slope={fit['slope']}，intercept={fit['intercept']}，"
                f"R²={fit['r_squared']}，n={fit['n']}"
            )

        from .charts import build_observation_charts

        raw_outcome = build_observation_charts(
            preflight.tables,
            preflight.mappings,
            title_prefix="拟合原始观测",
            goal="fit",
            fit_range=fit_range,
        )
        charts = list(raw_outcome.charts) + fit_charts
        summary = _fit_summary(preflight, group_summaries)
        limitations = list(
            dict.fromkeys([*_fit_limitations(preflight, group_summaries), *raw_outcome.limitations])
        )
        sample_sizes = [
            f"{item.get('group') or '全体'} n={item.get('value')}"
            for item in metrics
            if item.get("name") == "n" and item.get("value") is not None
        ]
        if sample_sizes:
            limitations.append("拟合样本量：" + "、".join(sample_sizes) + "。")
        confirmation_record = _confirmation_record(
            preflight, confirmation, record, context, user_id=user_id
        )
        warnings = list(dict.fromkeys([*preflight.warnings, *raw_outcome.warnings]))
        if any(
            item.status != "match"
            for item in preflight.checks
            if item.dimension in ("experimental_conditions", "measurement_method", "sample_scope")
        ):
            warnings.append(
                "预检查中存在未合并的条件或方法差异；拟合结果只使用数据侧原始观测，"
                "不能直接与外部报告值合并。"
            )
        record.fit_state = "completed"
        record.processing_status = (
            ProcessingStatus.PARTIAL.value if warnings else ProcessingStatus.COMPLETED.value
        )
        record.comparability_status = "comparable"
        record.summary = summary
        record.metrics = metrics
        record.charts = charts
        record.limitations = limitations
        record.warnings = warnings
        record.fit_preflight = {
            **preflight.to_dict(),
            "fit_state": "completed",
            "preflight_state": preflight.fit_state,
            "final_state": "completed",
            "confirmation_id": confirmation_record["confirmation_id"],
        }
        record.fit_confirmation = confirmation_record
        record.fit_fingerprint = preflight.fingerprint
        grouping_note = (
            f"；按 {preflight.grouping.get('column_name')} 分组分别拟合"
            if preflight.grouping
            else "；组间合并为一条拟合"
        )
        record.method = (
            f"{CURVE_FIT} · {MODEL_NAME}（普通最小二乘 {preflight.model['formula']}；"
            f"x={x_unit or '单位未记录'}，y={y_unit or '单位未记录'}；"
            f"拟合范围 {fit_range.get('x_min')}–{fit_range.get('x_max')}{grouping_note}）"
        )
        record.evidence_ids = list(preflight.evidence_ids)
        if persist and store is not None:
            store.add(record)
        data = {
            "analysis": record.to_dict(),
            "analysis_id": record.id,
            "fit_state": "completed",
            "fit_preflight": record.fit_preflight,
            "fit_confirmation": confirmation_record,
            "comparability_status": "comparable",
            "computed_by": "labbox.tasks.statistics",
        }
        return TaskResult.ok(
            task_type="data_analysis",
            box_id=context.box_id,
            status=(
                ProcessingStatus.PARTIAL if warnings else ProcessingStatus.COMPLETED
            ),
            data=data,
            answer=summary,
            warnings=warnings,
            citations=broker.citations(),
            request_id=request_id,
        )
    except TaskError as exc:
        record.fit_state = "failed"
        record.processing_status = ProcessingStatus.FAILED.value
        record.warnings = [*record.warnings, exc.message]
        if record.fit_preflight:
            record.fit_preflight = {
                **record.fit_preflight,
                "preflight_state": record.fit_preflight.get("fit_state"),
                "fit_state": "failed",
                "final_state": "failed",
            }
        if persist and store is not None:
            store.add(record)
        return _failure(
            context,
            request_id,
            exc.code,
            details=exc.details or {"box_id": context.box_id},
            needs=[_needs_input("fit_data", exc.message, "拟合执行失败")],
            analysis=record,
        )
    except Exception as exc:  # noqa: BLE001 - a fit crash must not become a 500
        record.fit_state = "failed"
        record.processing_status = ProcessingStatus.FAILED.value
        if record.fit_preflight:
            record.fit_preflight = {
                **record.fit_preflight,
                "preflight_state": record.fit_preflight.get("fit_state"),
                "fit_state": "failed",
                "final_state": "failed",
            }
        if persist and store is not None:
            store.add(record)
        error = TaskError(
            FIT_EXECUTION_FAILED,
            details={"reason": type(exc).__name__, "box_id": context.box_id},
        )
        return _failure(
            context,
            request_id,
            error.code,
            details=error.details or {"box_id": context.box_id},
            needs=[_needs_input("fit_data", error.message, "拟合执行异常")],
            analysis=record,
        )


def _apply_confirmed_mappings(
    preflight: FitPreflight, confirmation: dict[str, Any]
) -> None:
    """Record the user's mapping approval on the saved result.

    The preflight snapshot keeps the original ``review_status`` so a reviewer can
    see what was proposed; the final ``variable_mappings`` may say ``confirmed``
    only because this confirmation named those mappings.
    """

    confirmed = {"confirm_mapping"} <= set(confirmation.get("confirmed_items") or [])
    if confirmation.get("confirm_all") is True or confirmation.get("mappings"):
        confirmed = True
    if not confirmed:
        return
    for mapping in preflight.mappings:
        mapping.review_status = ReviewStatus.CONFIRMED.value


def _points_for_execution(preflight: FitPreflight) -> dict[str | None, list[tuple[float, float, str | None]]]:
    grouped: dict[str | None, list[tuple[float, float, str | None]]] = {}
    for item in preflight.series:
        if preflight.grouping:
            for x_value, y_value, group in item.points:
                grouped.setdefault(group, []).append((x_value, y_value, group))
        else:
            grouped.setdefault(None, []).extend(item.points)
    if not grouped:
        grouped[None] = []
    return grouped


def _requested_target_unit(
    unit_conversions: Sequence[dict[str, Any]], mappings: Sequence[VariableMapping]
) -> str | None:
    for raw in unit_conversions:
        if not isinstance(raw, dict):
            continue
        to_unit = str(raw.get("to_unit") or "").strip()
        if not to_unit:
            continue
        dataset_id = str(raw.get("dataset_id") or "").strip()
        column_name = str(raw.get("column_name") or "").strip()
        from_unit = str(raw.get("from_unit") or "").strip()
        if not column_name and not from_unit:
            continue
        for mapping in mappings:
            if dataset_id and dataset_id != mapping.dataset_id:
                continue
            if column_name and _normalize_key(column_name) != _normalize_key(
                mapping.column_name
            ):
                continue
            if (
                from_unit
                and mapping.dataset_unit
                and not same_unit(from_unit, mapping.dataset_unit)
            ):
                continue
            return to_unit
    return None


def _convert_series_units(
    series: Sequence[_Series], unit_plan: dict[str, Any]
) -> None:
    conversions = [item for item in unit_plan.get("conversions") or [] if isinstance(item, dict)]
    if not conversions:
        return
    targets = unit_plan.get("target_units") or {}
    for item in series:
        converted: list[tuple[float, float, str | None]] = []
        for x_value, y_value, group in item.points:
            x_out, y_out = x_value, y_value
            for entry in conversions:
                if entry.get("dataset_id") != item.dataset_id:
                    continue
                if entry.get("role") == "x" and entry.get("column_name") == item.x_column:
                    x_out = _apply_conversion(x_out, entry)
                    item.x_unit = targets.get("x") or item.x_unit
                if entry.get("role") == "y" and entry.get("column_name") == item.y_column:
                    y_out = _apply_conversion(y_out, entry)
                    item.y_unit = targets.get("y") or item.y_unit
            converted.append((x_out, y_out, group))
        item.points = converted


def _apply_conversion(value: float, entry: dict[str, Any]) -> float:
    rule = ConversionRule(
        rule_id=str(entry.get("rule_id") or "unit"),
        family=str(entry.get("family") or ""),
        from_unit=str(entry.get("from_unit") or ""),
        to_unit=str(entry.get("to_unit") or ""),
        factor=float(entry.get("factor") or 1.0),
        offset=float(entry.get("offset") or 0.0),
    )
    return convert_values([value], rule)[0]


# --- building helpers --------------------------------------------------------


def _build_series(
    x_mappings: Sequence[VariableMapping],
    y_mappings: Sequence[VariableMapping],
    group_map: VariableMapping | None,
    tables: Sequence[DatasetTable],
    fit_options: dict[str, Any],
) -> tuple[list[_Series], dict[str, Any] | None, list[FitCheck]]:
    checks: list[FitCheck] = []
    series: list[_Series] = []
    by_dataset_x: dict[str, list[VariableMapping]] = {}
    by_dataset_y: dict[str, list[VariableMapping]] = {}
    for mapping in x_mappings:
        by_dataset_x.setdefault(mapping.dataset_id, []).append(mapping)
    for mapping in y_mappings:
        by_dataset_y.setdefault(mapping.dataset_id, []).append(mapping)

    for dataset_id, x_list in by_dataset_x.items():
        y_list = by_dataset_y.get(dataset_id)
        if not y_list:
            continue
        x_map, y_map = x_list[0], y_list[0]
        if x_map.column_name == y_map.column_name:
            checks.append(
                FitCheck(
                    dimension="variable_meaning",
                    item="x/y",
                    item_label="自变量与因变量",
                    status="mismatch",
                    blocking=True,
                    difference="自变量和因变量指向同一列，不能拟合成斜率。",
                    impact="模型需要两个不同的变量。",
                    action="stop",
                    source={"side": "request", "dataset_id": dataset_id},
                )
            )
            return series, None, checks
        table = _table_for(tables, dataset_id)
        group_column = _group_column(group_map, fit_options, table)
        if group_column and find_column(table.dataset, group_column) is None:
            checks.append(
                FitCheck(
                    dimension="grouping",
                    item=group_column,
                    item_label="分组方案",
                    status="mismatch",
                    blocking=True,
                    difference=f"数据集「{table.dataset.name}」中没有分组列「{group_column}」。",
                    impact="无法按该列分组拟合。",
                    action="confirm_grouping",
                    source={"side": "dataset", "dataset_id": dataset_id},
                )
            )
        points, x_count, y_count = _paired_points(
            table, x_map.column_name, y_map.column_name, group_column
        )
        series.append(
            _Series(
                dataset_id=dataset_id,
                dataset_name=table.dataset.name,
                x_column=x_map.column_name,
                y_column=y_map.column_name,
                x_unit=x_map.dataset_unit,
                y_unit=y_map.dataset_unit,
                group_column=group_column,
                points=points,
                source_ids=[dataset_id],
            )
        )
        checks.append(
            FitCheck(
                dimension="source",
                item=dataset_id,
                item_label="数据来源",
                status="match",
                left={
                    "side": "dataset",
                    "dataset_id": dataset_id,
                    "dataset_name": table.dataset.name,
                    "x": x_map.column_name,
                    "y": y_map.column_name,
                    "numeric_x_count": x_count,
                    "numeric_y_count": y_count,
                    "paired_points": len(points),
                },
                source={"side": "dataset", "dataset_id": dataset_id},
                difference=f"数据集「{table.dataset.name}」有 {len(points)} 组原始观测点。",
                impact="只读取本盒数据集的行，不使用论文汇总参数。",
            )
        )

    if not series and x_mappings and y_mappings:
        x_map = x_mappings[0]
        y_map = y_mappings[0]
        align_by = str(fit_options.get("align_by") or "").strip()
        left = _table_for(tables, x_map.dataset_id)
        right = _table_for(tables, y_map.dataset_id)
        if align_by:
            group_column = _group_column(group_map, fit_options, left)
            points, left_count, right_count = _joined_points(
                left, x_map.column_name, right, y_map.column_name, align_by, group_column
            )
            if points:
                series.append(
                    _Series(
                        dataset_id=left.dataset.id,
                        dataset_name=f"{left.dataset.name} + {right.dataset.name}",
                        x_column=x_map.column_name,
                        y_column=y_map.column_name,
                        x_unit=x_map.dataset_unit,
                        y_unit=y_map.dataset_unit,
                        group_column=group_column,
                        points=points,
                        source_ids=[left.dataset.id, right.dataset.id],
                        alignment={"column_name": align_by, "left": left.dataset.id, "right": right.dataset.id},
                    )
                )
                checks.append(
                    FitCheck(
                        dimension="alignment",
                        item=align_by,
                        item_label="行对齐",
                        status="match",
                        difference=(
                            f"按「{align_by}」把 {left.dataset.name} 的 x 与 "
                            f"{right.dataset.name} 的 y 对齐，得到 {len(points)} 组观测。"
                        ),
                        impact="行对齐方式已写入拟合配置，数据变化会使确认失效。",
                        source={"side": "dataset", "dataset_id": left.dataset.id},
                    )
                )
                return series, None, checks
            return (
                series,
                {
                    "message": f"按「{align_by}」没有对齐出任何成对观测点。",
                    "options": _common_columns(left, right),
                },
                checks,
            )
        return (
            series,
            {
                "message": (
                    "自变量与因变量来自不同数据集，但没有确认行对齐列；"
                    "请提供 align_by 后再合并。"
                ),
                "options": _common_columns(left, right),
            },
            checks,
        )
    return series, None, checks


def _paired_points(
    table: DatasetTable, x_column: str, y_column: str, group_column: str | None
) -> tuple[list[tuple[float, float, str | None]], int, int]:
    points: list[tuple[float, float, str | None]] = []
    x_count = 0
    y_count = 0
    for row in table.rows:
        x = _as_float(row.get(x_column, ""))
        y = _as_float(row.get(y_column, ""))
        if x is not None:
            x_count += 1
        if y is not None:
            y_count += 1
        if x is None or y is None:
            continue
        group = str(row.get(group_column, "")).strip() if group_column else None
        points.append((x, y, group or None))
    return points, x_count, y_count


def _joined_points(
    left: DatasetTable,
    x_column: str,
    right: DatasetTable,
    y_column: str,
    align_column: str,
    group_column: str | None,
) -> tuple[list[tuple[float, float, str | None]], int, int]:
    if find_column(left.dataset, align_column) is None or find_column(
        right.dataset, align_column
    ) is None:
        return [], 0, 0
    right_values: dict[str, str] = {}
    for row in right.rows:
        key = str(row.get(align_column, "")).strip()
        if key and key not in right_values:
            right_values[key] = str(row.get(y_column, ""))
    points: list[tuple[float, float, str | None]] = []
    left_count = 0
    right_count = 0
    for row in left.rows:
        key = str(row.get(align_column, "")).strip()
        if not key:
            continue
        x = _as_float(row.get(x_column, ""))
        y = _as_float(right_values.get(key, ""))
        if x is not None:
            left_count += 1
        if y is not None:
            right_count += 1
        if x is None or y is None:
            continue
        group = str(row.get(group_column, "")).strip() if group_column else None
        points.append((x, y, group or None))
    return points, left_count, right_count


def _apply_group_column(
    series: Sequence[_Series], tables: Sequence[DatasetTable], group_by: str
) -> None:
    if not group_by:
        return
    for item in series:
        left = _table_for(tables, item.dataset_id)
        if item.alignment:
            right_id = item.alignment.get("right")
            right = next(
                (table for table in tables if table.dataset.id == right_id), None
            )
            if right is None:
                continue
            points, _left_count, _right_count = _joined_points(
                left,
                item.x_column,
                right,
                item.y_column,
                str(item.alignment.get("column_name") or ""),
                group_by,
            )
        else:
            points, _x_count, _y_count = _paired_points(
                left, item.x_column, item.y_column, group_by
            )
        item.group_column = group_by
        item.points = points


def _varies_within_groups(
    table: DatasetTable, column: dict[str, Any], group_column: str
) -> bool:
    name = str(column.get("name"))
    values: dict[str, set[str]] = {}
    for row in table.rows:
        group = str(row.get(group_column, "")).strip()
        value = str(row.get(name, "")).strip()
        if not group or not value:
            continue
        values.setdefault(group, set()).add(value)
    return any(len(items) > 1 for items in values.values())


def _group_column(
    group_map: VariableMapping | None, fit_options: dict[str, Any], table: DatasetTable
) -> str | None:
    requested = str(fit_options.get("group_by") or "").strip()
    if requested:
        return requested
    if group_map and group_map.dataset_id == table.dataset.id:
        return group_map.column_name
    return None


def _fit_mode(series: Sequence[_Series], grouping: dict[str, Any] | None) -> str:
    if grouping:
        return "grouped_fit"
    if len(series) > 1 or any(item.alignment for item in series):
        return "cross_source_merge"
    return "single_source"


def _fit_quantities(
    x_mappings: Sequence[VariableMapping], group_map: VariableMapping | None
) -> set[str]:
    out: set[str] = set()
    for mapping in x_mappings:
        quantity = _quantity_from_text(str(mapping.standard_name or "")) or _quantity_from_text(
            str(mapping.column_name or "")
        )
        if quantity:
            out.add(quantity)
    if group_map:
        quantity = _quantity_from_text(str(group_map.standard_name or "")) or _quantity_from_text(
            str(group_map.column_name or "")
        )
        if quantity:
            out.add(quantity)
    return out


# --- report helpers ----------------------------------------------------------


def _paper_requested_as_source(fit_options: dict[str, Any]) -> bool:
    raw = fit_options.get("fit_sources") or fit_options.get("merge_sources") or []
    if isinstance(raw, str):
        raw = [raw]
    wanted = {
        "paper",
        "papers",
        "experiment_info",
        "experiment",
        "论文",
        "论文参数",
        "实验卡片",
    }
    return any(str(item).strip().lower() in wanted for item in raw)


def _model_spec(fit_options: dict[str, Any]) -> dict[str, Any]:
    name = str(fit_options.get("model") or MODEL_NAME).strip().lower()
    spec = SUPPORTED_MODELS.get(name)
    if spec:
        return dict(spec)
    return {
        "name": name,
        "label": name,
        "formula": None,
        "applicability": "该模型尚未接入，不能确认其适用数据形态。",
        "supported": False,
    }


def _resolve_tables(
    request: TaskRequest, context: BoxContext, datasets: DatasetStore
) -> tuple[list[DatasetTable], list[dict[str, Any]]]:
    tables: list[DatasetTable] = []
    issues: list[dict[str, Any]] = []
    for dataset_id in request.dataset_ids:
        table = datasets.get(dataset_id, context.box_id)
        if table is None:
            issues.append(
                {
                    "code": FIT_NO_RAW_OBSERVATIONS,
                    "dataset_id": dataset_id,
                    "message": "请求的数据集不在当前课题盒子中，无法读取原始观测。",
                }
            )
            continue
        tables.append(table)
    return tables, issues


def _resolve_paper_records(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any,
) -> tuple[list[ExperimentInfo], list[str]]:
    warnings: list[str] = []
    records: list[ExperimentInfo] = []
    if request.experiment_info_ids and experiments is None:
        warnings.append("当前未接入实验信息存储，指定的实验记录未作为论文参考。")
    if request.experiment_info_ids:
        for experiment_id in request.experiment_info_ids:
            record = (
                experiments.get(experiment_id, context.box_id)
                if experiments is not None
                else None
            )
            if record is None:
                warnings.append(
                    "请求的实验信息不属于当前课题盒子或不存在，未作为论文参考。"
                )
                continue
            records.append(record)
    for paper_id in request.paper_ids:
        if any(record.paper_id == paper_id for record in records):
            continue
        paper = broker.paper(paper_id)
        if paper is None:
            warnings.append("请求的论文不在当前课题盒子中，未作为论文参考。")
            continue
        stored = (
            list(experiments.list(context.box_id, paper_id=paper_id))
            if experiments is not None
            else []
        )
        if stored:
            records.extend(item for item in stored if not item.is_empty())
            continue
        run = extract_from_store(broker.papers, box_id=context.box_id, paper_id=paper_id)
        if run.failed:
            warnings.append(
                f"《{paper.title or paper_id}》无法读取实验信息："
                f"{run.error.message if run.error else '提取未完成'}"
            )
            continue
        extracted = [item for item in run.records if not item.is_empty()]
        records.extend(extracted)
        if experiments is not None and extracted:
            for record in extracted:
                try:
                    experiments.add(record)
                except Exception:  # noqa: BLE001 - a card outside this box is not used
                    warnings.append("部分实验卡片无法写入当前盒子，未作为参考。")
    return records, warnings


def _sources(
    request: TaskRequest,
    series: Sequence[_Series],
    tables: Sequence[DatasetTable],
    records: Sequence[ExperimentInfo],
    broker: EvidenceBroker,
    *,
    paper_as_fit_source: bool = False,
) -> list[FitSource]:
    out: list[FitSource] = []
    used = {item.dataset_id for item in series}
    for table in tables:
        out.append(
            FitSource(
                source_type="dataset",
                source_id=table.dataset.id,
                label=table.dataset.name,
                role="fit_source" if table.dataset.id in used else "unused",
                dataset_id=table.dataset.id,
                raw_observation_count=sum(
                    len(item.points) for item in series if item.dataset_id == table.dataset.id
                ),
                numeric_x_count=table.dataset.row_count or len(table.rows),
                numeric_y_count=table.dataset.row_count or len(table.rows),
                row_count=table.dataset.row_count,
                versions=_dataset_version(table),
                warnings=list(table.dataset.warnings),
            )
        )
    for record in records:
        paper = broker.paper(record.paper_id) if record.paper_id else None
        out.append(
            FitSource(
                source_type="paper",
                source_id=record.paper_id or record.id,
                label=paper.title if paper else record.paper_id,
                role=(
                    "fit_source"
                    if paper_as_fit_source or not series
                    else "reference"
                ),
                paper_id=record.paper_id,
                experiment_info_id=record.id,
                raw_observation_count=0,
                row_count=0,
                versions=_experiment_version(record),
                reported_parameters=_reported_parameters(record),
            )
        )
    return out


def _reported_parameters(record: ExperimentInfo) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in [*record.results, *record.variables]:
        if entry.name in _SUMMARY_NAMES or _SUMMARY_COLUMN_RE.search(entry.name):
            out.append(
                {
                    "experiment_info_id": record.id,
                    "name": entry.name,
                    "raw_value": entry.raw_value,
                    "unit": entry.unit,
                    "evidence_ids": list(entry.evidence_ids),
                }
            )
    return out


def _variables_report(
    x_mappings: Sequence[VariableMapping],
    y_mappings: Sequence[VariableMapping],
    group_map: VariableMapping | None,
    target_units: dict[str, str | None],
) -> dict[str, Any]:
    def payload(mapping: VariableMapping | None, role: str) -> dict[str, Any] | None:
        if mapping is None:
            return None
        column_label = label_for(
            _quantity_from_text(str(mapping.standard_name or "")) or mapping.column_name
        )
        return {
            "role": role,
            "dataset_id": mapping.dataset_id,
            "column_name": mapping.column_name,
            "standard_name": mapping.standard_name,
            "label": column_label,
            "unit": mapping.dataset_unit,
            "target_unit": target_units.get(role),
            "paper_variable_name": mapping.paper_variable_name,
            "paper_unit": mapping.paper_unit,
            "review_status": mapping.review_status,
            "data_type": mapping.data_type,
        }

    x_first = x_mappings[0] if x_mappings else None
    y_first = y_mappings[0] if y_mappings else None
    return {
        "x": payload(x_first, "x"),
        "y": payload(y_first, "y"),
        "group": payload(group_map, "group"),
        "x_all": [payload(item, "x") for item in x_mappings],
        "y_all": [payload(item, "y") for item in y_mappings],
    }


def _summary_and_limitations(
    *,
    fit_state: str,
    fit_mode: str,
    model: dict[str, Any],
    variables: dict[str, Any],
    series: Sequence[_Series],
    checks: Sequence[FitCheck],
    blocking: Sequence[dict[str, Any]],
    confirmations: Sequence[dict[str, Any]],
    fit_range: dict[str, Any],
    grouping: dict[str, Any] | None,
    unit_plan: dict[str, Any],
) -> tuple[str, list[str]]:
    x = variables.get("x") or {}
    y = variables.get("y") or {}
    points = sum(len(item.points) for item in series)
    head = (
        f"拟合预检查：{model['label']}，x={x.get('label') or '未指定'}"
        f"（{x.get('unit') or '单位未记录'}），y={y.get('label') or '未指定'}"
        f"（{y.get('unit') or '单位未记录'}）；{fit_mode}；原始配对观测点 {points} 个。"
    )
    if fit_state == "blocked":
        reasons = "；".join(item["message"] for item in blocking[:3])
        summary = f"{head}未通过：{reasons}。未调用拟合代码。"
    elif fit_state == "awaiting_confirmation":
        items = "；".join(item["prompt"] for item in confirmations[:4])
        summary = f"{head}等待用户确认：{items}。未调用拟合代码。"
    else:
        summary = f"{head}预检查通过，无待确认项。"
    limitations = [
        f"模型只覆盖 {model['label']}；其他动力学或等温模型尚未接入。",
        "拟合只使用盒内数据集的原始观测行，不使用论文的汇总值、速率常数或 R²。",
        (
            f"拟合范围 x = {fit_range.get('x_min')}–{fit_range.get('x_max')}，区间外为外推。"
            if fit_range.get("x_min") is not None and fit_range.get("x_max") is not None
            else "拟合范围尚未确定：缺少可用的自变量观测。"
        ),
    ]
    if grouping:
        limitations.append(
            "按「" + str(grouping.get("column_name")) + "」分组分别拟合，组间数据未合并。"
        )
    if unit_plan.get("conversions"):
        limitations.append(
            "单位换算是经用户确认后才执行的；未确认的换算没有用于拟合。"
        )
    if fit_mode == "cross_source_merge":
        limitations.append("跨来源拟合只合并了通过单位与条件核对的数据行。")
    return summary, limitations


def _fit_summary(preflight: FitPreflight, groups: Sequence[str]) -> str:
    x = preflight.variables.get("x") or {}
    y = preflight.variables.get("y") or {}
    x_label = x.get("label") or (preflight.series[0].x_column if preflight.series else "x")
    y_label = y.get("label") or (preflight.series[0].y_column if preflight.series else "y")
    unit_plan = preflight.unit_plan
    head = (
        f"对 {x_label}（{unit_plan['target_units'].get('x') or '单位未记录'}）与 "
        f"{y_label}（{unit_plan['target_units'].get('y') or '单位未记录'}）做"
        f"{preflight.model['label']}："
    )
    if preflight.grouping:
        head = (
            f"按「{preflight.grouping.get('column_name')}」分 {len(preflight.grouping.get('levels') or [])} 组"
            "分别做" + preflight.model["label"] + "（组间不合并）："
        )
    body = "；".join(groups)
    if unit_plan.get("conversions"):
        body += "。单位换算：" + "、".join(
            f"{item.get('from_unit')} → {item.get('to_unit')}"
            for item in unit_plan["conversions"]
        )
    return head + body + "。"


def _fit_limitations(
    preflight: FitPreflight, groups: Sequence[str]
) -> list[str]:
    limitations = list(preflight.limitations)
    if preflight.series:
        xs = [point[0] for item in preflight.series for point in item.points]
        if xs:
            limitations.append(
                f"观测到的 x 范围为 {min(xs)}–{max(xs)}；拟合范围外的预测属于外推。"
            )
    limitations.append("残差标准差按 n-2 自由度计算；未检验异常值与加权需求。")
    if preflight.grouping:
        limitations.append("每个分组独立拟合，未检验组间斜率差异的显著性。")
    limitations.append("结果只对应确认时的数据版本和变量映射；数据变化后需重新预检查。")
    return list(dict.fromkeys(limitations))


def _confirmation_record(
    preflight: FitPreflight,
    confirmation: dict[str, Any],
    record: AnalysisResult,
    context: BoxContext,
    *,
    user_id: str | None,
) -> dict[str, Any]:
    return {
        "confirmation_id": str(confirmation.get("confirmation_id") or new_id()),
        "preflight_id": preflight.preflight_id,
        "analysis_id": record.id,
        "box_id": context.box_id,
        "user_id": user_id or confirmation.get("user_id") or preflight.request.get("user_id"),
        "fingerprint": preflight.fingerprint,
        "confirmed": True,
        "confirmation_kind": str(confirmation.get("confirmation_kind") or "user"),
        "confirmed_items": list(
            dict.fromkeys(
                [
                    *(confirmation.get("confirmed_items") or []),
                    *[
                        item.get("id")
                        for item in preflight.confirmations_required
                        if item.get("id")
                    ],
                ]
            )
        ),
        "confirmed_at": utc_now(),
        "model": preflight.model.get("name"),
        "mappings": _mapping_payload(preflight.mappings),
        "conversions": [
            {**dict(item), "applied": True}
            for item in preflight.unit_plan.get("conversions") or []
        ],
        "grouping": _plain(preflight.grouping) if preflight.grouping else None,
        "fit_range": _plain(preflight.fit_range),
        "source_scope": {
            "dataset_ids": [table.dataset.id for table in preflight.tables],
            "paper_ids": [record_item.paper_id for record_item in preflight.records if record_item.paper_id],
            "experiment_info_ids": [record_item.id for record_item in preflight.records],
        },
        "notes": list(confirmation.get("notes") or []),
    }


def _automatic_confirmation(
    preflight: FitPreflight, request: TaskRequest, record: AnalysisResult
) -> dict[str, Any]:
    return {
        "confirmation_id": new_id(),
        "preflight_id": preflight.preflight_id,
        "analysis_id": record.id,
        "box_id": preflight.box_id,
        "user_id": request.user_id,
        "fingerprint": preflight.fingerprint,
        "confirmed": True,
        "confirmation_kind": "preflight_pass",
        "confirmed_items": [],
        "confirmed_at": utc_now(),
        "model": preflight.model.get("name"),
        "mappings": _mapping_payload(preflight.mappings),
        "conversions": [
            {**dict(item), "applied": True}
            for item in preflight.unit_plan.get("conversions") or []
        ],
        "grouping": _plain(preflight.grouping) if preflight.grouping else None,
        "fit_range": _plain(preflight.fit_range),
        "notes": ["预检查没有需要用户决定的项目，由服务端记录自动通过。"],
    }


# --- validation --------------------------------------------------------------


def _validate_confirmation(
    stored: AnalysisResult, confirmation: dict[str, Any] | None, *, should_confirm: bool
) -> tuple[str, dict[str, Any], str] | None:
    if not isinstance(confirmation, dict) or not confirmation:
        return (
            FIT_CONFIRMATION_REQUIRED,
            {"analysis_id": stored.id, "reason": "missing_confirmation"},
            "请提交预检查指纹与待确认项，confirmed=true 单独不能授权拟合。",
        )
    if not should_confirm:
        return None
    if confirmation.get("confirmed") is not True:
        return (
            FIT_CONFIRMATION_REQUIRED,
            {"analysis_id": stored.id, "reason": "not_confirmed"},
            "确认必须显式包含 confirmed=true。",
        )
    fingerprint = str(confirmation.get("fingerprint") or "").strip()
    if not fingerprint:
        return (
            FIT_CONFIRMATION_INVALID,
            {"analysis_id": stored.id, "reason": "missing_fingerprint"},
            "确认必须携带预检查指纹，不能只传 confirmed=true。",
        )
    if fingerprint != stored.fit_fingerprint:
        return (
            FIT_CONFIRMATION_STALE,
            {
                "analysis_id": stored.id,
                "expected_fingerprint": stored.fit_fingerprint,
                "received_fingerprint": fingerprint,
            },
            "确认指纹与预检查不一致，请重新打开预检查后确认。",
        )
    preflight_id = str(confirmation.get("preflight_id") or "").strip()
    expected_id = str((stored.fit_preflight or {}).get("preflight_id") or "").strip()
    if preflight_id and expected_id and preflight_id not in (expected_id, stored.id):
        return (
            FIT_CONFIRMATION_INVALID,
            {
                "analysis_id": stored.id,
                "expected_preflight_id": expected_id,
                "received_preflight_id": preflight_id,
            },
            "确认指向的不是这次预检查。",
        )
    box_id = str(confirmation.get("box_id") or "").strip()
    if box_id and box_id != stored.box_id:
        return (
            FIT_CONFIRMATION_INVALID,
            {"analysis_id": stored.id, "reason": "box_mismatch"},
            "确认不属于当前课题盒子。",
        )
    if confirmation.get("model") and confirmation.get("model") != (
        (stored.fit_preflight or {}).get("model") or {}
    ).get("name"):
        return (
            FIT_CONFIRMATION_INVALID,
            {"analysis_id": stored.id, "reason": "model_changed"},
            "确认的模型与预检查不一致。",
        )
    return None


def _confirmation_gap(preflight: FitPreflight, confirmation: dict[str, Any]) -> list[str]:
    required = [str(item.get("id")) for item in preflight.confirmations_required]
    if confirmation.get("confirm_all") is True:
        return []
    supplied = {str(item) for item in confirmation.get("confirmed_items") or []}
    if CONFIRM_MAPPING in required:
        if "mappings" in confirmation:
            if _mappings_equal(confirmation.get("mappings"), preflight.variables):
                supplied.add(CONFIRM_MAPPING)
            else:
                supplied.discard(CONFIRM_MAPPING)
    if CONFIRM_CONVERSION in required:
        if "conversions" in confirmation:
            if _conversions_equal(
                confirmation.get("conversions"), preflight.unit_plan.get("conversions") or []
            ):
                supplied.add(CONFIRM_CONVERSION)
            else:
                supplied.discard(CONFIRM_CONVERSION)
    if CONFIRM_GROUPING in required:
        if "group_by" in confirmation:
            expected = (preflight.grouping or {}).get("column_name")
            if str(confirmation.get("group_by") or "") == str(expected or ""):
                supplied.add(CONFIRM_GROUPING)
            else:
                supplied.discard(CONFIRM_GROUPING)
    if CONFIRM_FIT_RANGE in required:
        if "fit_range" in confirmation:
            if _fit_range_equal(confirmation.get("fit_range"), preflight.fit_range):
                supplied.add(CONFIRM_FIT_RANGE)
            else:
                supplied.discard(CONFIRM_FIT_RANGE)
    if CONFIRM_ALIGNMENT in required:
        if "align_by" in confirmation:
            expected = next(
                (item.alignment for item in preflight.series if item.alignment), {}
            )
            if str(confirmation.get("align_by") or "") == str(
                expected.get("column_name") or ""
            ):
                supplied.add(CONFIRM_ALIGNMENT)
            else:
                supplied.discard(CONFIRM_ALIGNMENT)
    return [item for item in required if item not in supplied]


def _mappings_equal(raw: Any, variables: dict[str, Any]) -> bool:
    if not isinstance(raw, list):
        return False
    expected = _mapping_payload_from_variables(variables)
    actual = [
        {
            "role": str(item.get("role") or ""),
            "dataset_id": str(item.get("dataset_id") or ""),
            "column_name": str(item.get("column_name") or ""),
            "standard_name": item.get("standard_name"),
            "paper_variable_name": item.get("paper_variable_name"),
            "paper_unit": item.get("paper_unit"),
        }
        for item in raw
        if isinstance(item, dict)
    ]
    return actual == expected


def _conversions_equal(raw: Any, expected: Sequence[dict[str, Any]]) -> bool:
    if not isinstance(raw, list):
        return False
    actual = [
        {
            "role": str(item.get("role") or ""),
            "dataset_id": str(item.get("dataset_id") or ""),
            "column_name": str(item.get("column_name") or ""),
            "from_unit": str(item.get("from_unit") or ""),
            "to_unit": str(item.get("to_unit") or ""),
        }
        for item in raw
        if isinstance(item, dict)
    ]
    wanted = [
        {
            "role": str(item.get("role") or ""),
            "dataset_id": str(item.get("dataset_id") or ""),
            "column_name": str(item.get("column_name") or ""),
            "from_unit": str(item.get("from_unit") or ""),
            "to_unit": str(item.get("to_unit") or ""),
        }
        for item in expected
        if isinstance(item, dict)
    ]
    return actual == wanted


def _fit_range_equal(raw: Any, expected: dict[str, Any]) -> bool:
    if not isinstance(raw, dict):
        return False
    return (
        _as_float(raw.get("x_min")) == _as_float(expected.get("x_min"))
        and _as_float(raw.get("x_max")) == _as_float(expected.get("x_max"))
    )


def _mapping_payload_from_variables(variables: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key in ("x", "y", "group"):
        item = variables.get(key)
        if not item:
            continue
        out.append(
            {
                "role": str(item.get("role") or key),
                "dataset_id": str(item.get("dataset_id") or ""),
                "column_name": str(item.get("column_name") or ""),
                "standard_name": item.get("standard_name"),
                "paper_variable_name": item.get("paper_variable_name"),
                "paper_unit": item.get("paper_unit"),
            }
        )
    return out


def _mapping_payload(mappings: Sequence[VariableMapping]) -> list[dict[str, Any]]:
    return [
        {
            "role": item.role,
            "dataset_id": item.dataset_id,
            "column_name": item.column_name,
            "standard_name": item.standard_name,
            "paper_variable_name": item.paper_variable_name,
            "paper_unit": item.paper_unit,
            "review_status": item.review_status,
        }
        for item in mappings
    ]


# --- persistence and results -------------------------------------------------


def _analysis_from_preflight(
    preflight: FitPreflight, request: TaskRequest, *, id: str | None = None
) -> AnalysisResult:
    status = (
        ProcessingStatus.FAILED
        if preflight.blocked
        else ProcessingStatus.PARTIAL
        if preflight.waiting
        else ProcessingStatus.COMPLETED
    )
    # Task 5.6: a blocked or awaiting preflight still shows the raw observations,
    # with the fit range marked, so the user can see the data the gate refused to
    # fit. Summary-only inputs (a paper's R², rate constant, or a table of reported
    # values) are not labelled "raw observations" and get no scatter/line chart.
    from .charts import ChartOutcome, build_observation_charts

    blocking_codes = {
        str(item.get("code")) for item in preflight.blocking_reasons
    }
    summary_blocked = bool(
        blocking_codes & {FIT_SOURCE_IS_SUMMARY, FIT_NO_RAW_OBSERVATIONS}
    )
    has_raw_observations = any(
        source.raw_observation_count for source in preflight.sources
    ) and not summary_blocked
    chart_outcome = ChartOutcome()
    extra_limitations: list[str] = []
    extra_warnings: list[str] = []
    if has_raw_observations:
        chart_outcome = build_observation_charts(
            preflight.tables,
            preflight.mappings,
            title_prefix="拟合预检查",
            goal="fit",
            fit_range=preflight.fit_range,
        )
    else:
        extra_limitations.append(
            "当前输入没有可用的原始观测点（数据缺失，或只有汇总值/已报告参数）；"
            "未绘制散点或折线，汇总值只能在分开分析中作对照，不用于重新拟合。"
        )
        extra_warnings.append(
            "没有可用的原始观测点：图表不会把汇总值或报告参数当作观测点。"
        )
    return AnalysisResult(
        id=id or new_id(),
        box_id=preflight.box_id,
        title=_fit_title(preflight),
        analysis_type=CURVE_FIT,
        dataset_ids=[table.dataset.id for table in preflight.tables],
        paper_ids=[record.paper_id for record in preflight.records if record.paper_id],
        experiment_info_ids=[record.id for record in preflight.records],
        variable_mappings=preflight.mappings,
        comparability_status=preflight.comparability_status,
        method=f"{CURVE_FIT} · {MODEL_NAME}（预检查，未执行拟合）",
        summary=preflight.summary,
        metrics=[],
        charts=list(chart_outcome.charts),
        limitations=list(
            dict.fromkeys(
                [*preflight.limitations, *chart_outcome.limitations, *extra_limitations]
            )
        ),
        warnings=list(
            dict.fromkeys(
                [*preflight.warnings, *chart_outcome.warnings, *extra_warnings]
            )
        ),
        evidence_ids=list(preflight.evidence_ids),
        comparability_checks=[
            dict(item) for item in preflight.comparability.get("checks") or []
        ],
        fit_state=preflight.fit_state,
        fit_preflight=preflight.to_dict(),
        fit_confirmation=None,
        fit_fingerprint=preflight.fingerprint,
        processing_status=status.value,
    )


def _preflight_result(
    preflight: FitPreflight,
    record: AnalysisResult,
    request: TaskRequest,
    context: BoxContext,
    *,
    persist: bool,
    extra_warnings: Sequence[str] = (),
    request_id: str | None = None,
) -> TaskResult:
    warnings = list(
        dict.fromkeys([*preflight.warnings, *record.warnings, *extra_warnings])
    )
    data = {
        "analysis": record.to_dict(),
        "analysis_id": record.id,
        "fit_state": preflight.fit_state,
        "fit_preflight": preflight.to_dict(),
        "fit_confirmation": record.fit_confirmation,
        "comparability_status": preflight.comparability_status,
        "computed_by": "labbox.tasks.fit",
        "fit_executed": False,
        "charts": [
            {
                "chart_type": chart.chart_type,
                "title": chart.title,
                "point_count": chart.point_count,
                "data_ref": chart.data_ref,
                "sources": list(chart.sources),
            }
            for chart in record.charts
        ],
    }
    if preflight.blocked:
        error = TaskError(
            _primary_error_code(preflight),
            details={
                "box_id": preflight.box_id,
                "blocking_reasons": preflight.blocking_reasons,
                "missing": [
                    INPUT_FIELDS.get(item.get("code"), "fit_data")
                    for item in preflight.blocking_reasons
                ],
            },
        )
        return TaskResult(
            task_type="data_analysis",
            status=ProcessingStatus.FAILED,
            box_id=context.box_id,
            data=data,
            answer=render_fit_preflight(preflight),
            warnings=warnings,
            error=error.error_info,
            needs_input=_needs_from_preflight(preflight),
            request_id=request_id or request.request_id,
        )
    return TaskResult(
        task_type="data_analysis",
        status=ProcessingStatus.PARTIAL if preflight.waiting else ProcessingStatus.COMPLETED,
        box_id=context.box_id,
        data=data,
        answer=render_fit_preflight(preflight),
        warnings=warnings,
        request_id=request_id or request.request_id,
    )


def _failure(
    context: BoxContext,
    request_id: str,
    code: str,
    *,
    details: dict[str, Any] | None = None,
    needs: Sequence[NeedsInput] = (),
    analysis: AnalysisResult | None = None,
    preflight: FitPreflight | None = None,
) -> TaskResult:
    data: dict[str, Any] = {}
    if analysis is not None:
        data["analysis"] = analysis.to_dict()
        data["analysis_id"] = analysis.id
        data["fit_state"] = analysis.fit_state
        data["fit_preflight"] = analysis.fit_preflight
    if preflight is not None:
        data["fit_preflight"] = preflight.to_dict()
        data["fit_state"] = preflight.fit_state
        data["comparability_status"] = preflight.comparability_status
    error = TaskError(code, details=details or {"box_id": context.box_id})
    return TaskResult(
        task_type="data_analysis",
        status=ProcessingStatus.FAILED,
        box_id=context.box_id,
        data=data,
        answer=error.message,
        error=error.error_info,
        needs_input=list(needs),
        request_id=request_id,
    )


def _request_from_record(record: AnalysisResult) -> TaskRequest:
    raw = dict((record.fit_preflight or {}).get("request") or {})
    return TaskRequest(
        box_id=record.box_id,
        question=str(raw.get("question") or ""),
        task_type="data_analysis",
        paper_ids=list(raw.get("paper_ids") or []),
        dataset_ids=list(raw.get("dataset_ids") or []),
        experiment_info_ids=list(raw.get("experiment_info_ids") or []),
        variable_mappings=[
            dict(item) for item in raw.get("variable_mappings") or [] if isinstance(item, dict)
        ],
        method=CURVE_FIT,
        data_context=dict(raw.get("data_context") or {}),
        unit_conversions=[
            dict(item) for item in raw.get("unit_conversions") or [] if isinstance(item, dict)
        ],
        fit_options=dict(raw.get("fit_options") or {}),
        user_id=raw.get("user_id"),
        analysis_id=record.id,
    )


def _fit_title(preflight: FitPreflight) -> str:
    datasets = "、".join(table.dataset.name for table in preflight.tables) or "盒内数据"
    papers = "、".join(
        dict.fromkeys(record.paper_id for record in preflight.records if record.paper_id)
    )
    suffix = f" vs {papers}" if papers else ""
    return f"拟合预检查：{datasets}{suffix}"


def render_fit_preflight(preflight: FitPreflight) -> str:
    lines = [preflight.summary]
    for item in preflight.blocking_reasons:
        lines.append(f"- 阻断：{item.get('message')}")
    for item in preflight.confirmations_required:
        lines.append(f"- 待确认：{item.get('prompt')}")
    if preflight.fit_state == "awaiting_confirmation":
        lines.append("尚未调用拟合代码；确认后服务端会重新校验数据指纹。")
    elif preflight.fit_state == "blocked":
        lines.append("本次没有调用拟合代码。")
    return "\n".join(lines)


# --- small helpers -----------------------------------------------------------


def _block(
    checks: list[FitCheck],
    blocking: list[dict[str, Any]],
    *,
    dimension: str,
    item: str,
    item_label: str,
    code: str,
    message: str,
    source: dict[str, Any] | None = None,
    action: str = "stop",
    options: Sequence[dict[str, Any]] = (),
    details: dict[str, Any] | None = None,
    check: FitCheck | None = None,
) -> None:
    if check is None:
        check = FitCheck(
            dimension=dimension,
            item=item,
            item_label=item_label,
            status="mismatch",
            blocking=True,
            difference=message,
            impact="该项不满足时，不能调用拟合代码。",
            action=action,
            source=source or {},
        )
        checks.append(check)
    else:
        check.blocking = True
        check.status = "mismatch"
    blocking.append(
        {
            "code": code,
            "message": message,
            "check_id": check.check_id,
            "dimension": check.dimension,
            "item": check.item,
            "action": action,
            "options": [dict(option) for option in options],
            "details": dict(details or {}),
        }
    )


def _ensure_blocking_records(
    checks: Sequence[FitCheck], blocking: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """A check marked blocking must also appear in `blocking_reasons`.

    A few checks are built directly (same column for x and y, a missing grouping
    column). This keeps the report's two views of "blocked" consistent.
    """

    out = [dict(item) for item in blocking]
    seen = {str(item.get("check_id")) for item in out}
    code_for = {
        "raw_observations": FIT_NO_RAW_OBSERVATIONS,
        "variable_meaning": FIT_VARIABLE_MEANING_MISMATCH,
        "unit": FIT_UNIT_INCOMPATIBLE,
        "grouping": FIT_GROUPING_REQUIRED,
        "alignment": FIT_ALIGNMENT_UNKNOWN,
        "experimental_conditions": FIT_CONDITION_INCOMPATIBLE,
        "measurement_method": FIT_METHOD_INCOMPATIBLE,
        "model": FIT_MODEL_UNSUPPORTED,
        "fit_range": FIT_CONDITION_INCOMPATIBLE,
    }
    for check in checks:
        if not check.blocking or check.check_id in seen:
            continue
        out.append(
            {
                "code": code_for.get(check.dimension, FIT_PREFLIGHT_BLOCKED),
                "message": check.difference or check.impact or "拟合预检查未通过。",
                "check_id": check.check_id,
                "dimension": check.dimension,
                "item": check.item,
                "action": check.action,
                "options": [],
                "details": {},
            }
        )
        seen.add(check.check_id)
    return out


def _require(
    confirmations: list[dict[str, Any]],
    confirmation_id: str,
    *,
    field: str,
    prompt: str,
    reason: str,
    options: Sequence[dict[str, Any]] | None = None,
) -> str:
    existing = next(
        (item for item in confirmations if item.get("id") == confirmation_id), None
    )
    if existing is None:
        existing = {
            "id": confirmation_id,
            "field": field,
            "prompt": prompt,
            "reason": reason,
            "options": [],
        }
        confirmations.append(existing)
    for option in options or ():
        if not isinstance(option, dict):
            continue
        if option not in existing["options"]:
            existing["options"].append(dict(option))
    return confirmation_id


def _merge_confirmations(
    target: list[dict[str, Any]], incoming: Iterable[dict[str, Any]]
) -> None:
    for item in incoming:
        _require(
            target,
            str(item.get("id") or "confirmation"),
            field=str(item.get("field") or ""),
            prompt=str(item.get("prompt") or ""),
            reason=str(item.get("reason") or ""),
            options=item.get("options") or [],
        )


def _next_actions(
    fit_state: str,
    blocking: Sequence[dict[str, Any]],
    confirmations: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    if blocking:
        codes = {item.get("code") for item in blocking}
        if FIT_NO_RAW_OBSERVATIONS in codes or FIT_SOURCE_IS_SUMMARY in codes:
            actions.append(
                {
                    "action": "provide_raw_data",
                    "label": "上传包含原始观测行（x、y 成对）的 CSV 后重新预检查",
                }
            )
        if FIT_GROUPING_REQUIRED in codes or FIT_CONDITION_INCOMPATIBLE in codes:
            actions.append(
                {
                    "action": "group_by_condition",
                    "label": "选择分组列分别拟合，或改为 separate_analysis 分别呈现",
                }
            )
        actions.append(
            {
                "action": "separate_analysis",
                "label": "不合并数据，改为分别拟合并报告各自结果",
            }
        )
    if confirmations:
        actions.append(
            {
                "action": "confirm_fit",
                "label": "确认模型、变量映射、单位、分组与拟合范围后提交确认",
                "confirmations": [item.get("id") for item in confirmations],
            }
        )
    if not blocking and not confirmations:
        actions.append({"action": "run_fit", "label": "预检查通过，可以执行拟合"})
    return actions


_ERROR_PRIORITY = (
    FIT_SOURCE_IS_SUMMARY,
    FIT_VARIABLE_MEANING_MISMATCH,
    FIT_NO_RAW_OBSERVATIONS,
    FIT_METHOD_INCOMPATIBLE,
    FIT_UNIT_INCOMPATIBLE,
    FIT_CONDITION_INCOMPATIBLE,
    FIT_GROUP_TOO_SMALL,
    FIT_ALIGNMENT_UNKNOWN,
    FIT_VARIABLE_MISSING,
    FIT_UNIT_UNKNOWN,
    FIT_GROUPING_REQUIRED,
    FIT_MODEL_UNSUPPORTED,
)


def _primary_error_code(preflight: FitPreflight) -> str:
    codes = {item.get("code") for item in preflight.blocking_reasons}
    for code in _ERROR_PRIORITY:
        if code in codes:
            return code
    return FIT_PREFLIGHT_BLOCKED


def _needs_from_preflight(preflight: FitPreflight) -> list[NeedsInput]:
    out: list[NeedsInput] = []
    seen: set[str] = set()
    for item in preflight.blocking_reasons:
        field = INPUT_FIELDS.get(item.get("code"), "fit_data")
        if field in seen:
            continue
        seen.add(field)
        out.append(
            NeedsInput(
                field=field,
                prompt=str(item.get("message") or "请补充拟合所需资料。"),
                reason=str(item.get("code") or "拟合预检查未通过"),
                options=list(item.get("options") or []),
                task_type="data_analysis",
            )
        )
    return out


def _needs_input(
    field: str,
    prompt: str,
    reason: str | None = None,
    options: Sequence[dict[str, Any]] = (),
) -> NeedsInput:
    return NeedsInput(
        field=field,
        prompt=prompt,
        reason=reason,
        options=[dict(item) for item in options],
        task_type="data_analysis",
    )


def _column_options(
    tables: Sequence[DatasetTable], *, role: str = "value"
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for table in tables:
        for column in table.dataset.columns:
            if role in ("x", "y") and column.get("data_type") not in ("number", "mixed"):
                continue
            out.append(
                {
                    "kind": "column",
                    "dataset_id": table.dataset.id,
                    "column_name": column.get("name"),
                    "data_type": column.get("data_type"),
                    "unit": column.get("unit"),
                    "label": f"{table.dataset.name} · "
                    f"{column.get('display_name') or column.get('name')}",
                }
            )
    return out


def _dataset_options(datasets: Iterable[Any]) -> list[dict[str, Any]]:
    return [
        {
            "kind": "dataset",
            "dataset_id": item.id,
            "label": item.name,
            "columns": [str(column.get("name")) for column in item.columns],
        }
        for item in datasets
    ]


def _common_columns(left: DatasetTable, right: DatasetTable) -> list[dict[str, Any]]:
    left_names = {str(column.get("name")) for column in left.dataset.columns}
    return [
        {
            "kind": "column",
            "dataset_id": right.dataset.id,
            "column_name": column.get("name"),
            "label": str(column.get("display_name") or column.get("name")),
        }
        for column in right.dataset.columns
        if str(column.get("name")) in left_names
    ]


def _dataset_side(
    table: DatasetTable,
    column: dict[str, Any],
    *,
    value: Any,
    unit: str | None,
) -> dict[str, Any]:
    return {
        "side": "dataset",
        "source_type": "dataset_column",
        "dataset_id": table.dataset.id,
        "dataset_name": table.dataset.name,
        "field": str(column.get("name")),
        "value": value,
        "unit": unit,
        "data_type": column.get("data_type"),
        "review_status": column.get("review_status"),
        "status": "reported" if value not in (None, "") else "not_reported",
    }


def _paper_entry_side(
    entry: StructuredValue | None, path: str | None, evidence_ids: Sequence[str]
) -> dict[str, Any]:
    if entry is None:
        return {
            "side": "paper",
            "source_type": "experiment_info",
            "field": path,
            "value": None,
            "unit": None,
            "status": "not_reported",
            "evidence_ids": list(evidence_ids),
        }
    return {
        "side": "paper",
        "source_type": "experiment_info",
        "field": path,
        "value": entry.raw_value,
        "unit": entry.unit,
        "normalized_value": entry.normalized_value,
        "normalized_unit": entry.normalized_unit,
        "review_status": entry.review_status,
        "status": "reported",
        "evidence_ids": list(evidence_ids),
    }


def _fit_range_report(
    series: Sequence[_Series],
    fit_options: dict[str, Any],
    confirmations: list[dict[str, Any]],
) -> dict[str, Any]:
    xs = [point[0] for item in series for point in item.points]
    observed_min = min(xs) if xs else None
    observed_max = max(xs) if xs else None
    raw = fit_options.get("fit_range")
    x_min = observed_min
    x_max = observed_max
    requested = None
    if isinstance(raw, dict):
        x_min = _as_float(raw.get("x_min")) if raw.get("x_min") is not None else x_min
        x_max = _as_float(raw.get("x_max")) if raw.get("x_max") is not None else x_max
        requested = [x_min, x_max]
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        x_min, x_max = _as_float(raw[0]), _as_float(raw[1])
        requested = [x_min, x_max]
    invalid = None
    if x_min is not None and x_max is not None and x_min >= x_max:
        invalid = f"拟合范围无效：x_min={x_min} 不小于 x_max={x_max}。"
    if invalid is None and x_min is not None and x_max is not None:
        inside = [
            point
            for item in series
            for point in item.points
            if x_min <= point[0] <= x_max
        ]
        if not inside:
            invalid = "拟合范围内没有有效观测点，请调整 x_min/x_max。"
    extrapolation = bool(
        requested
        and observed_min is not None
        and observed_max is not None
        and (x_min < observed_min or x_max > observed_max)
    )
    if extrapolation:
        confirmation_id = _require(
            confirmations,
            CONFIRM_FIT_RANGE,
            field="fit_options.fit_range",
            prompt=(
                f"拟合范围 {x_min}–{x_max} 超出观测范围 {observed_min}–{observed_max}，"
                "区间外属于外推，是否仍按该范围拟合？"
            ),
            reason="请求的拟合范围需要确认外推风险",
            options=[
                {
                    "kind": "fit_range",
                    "x_min": x_min,
                    "x_max": x_max,
                    "observed_min": observed_min,
                    "observed_max": observed_max,
                    "extrapolation": True,
                }
            ],
        )
    else:
        confirmation_id = None
    return {
        "x_min": x_min,
        "x_max": x_max,
        "observed_min": observed_min,
        "observed_max": observed_max,
        "requested": requested,
        "source": "requested" if requested else "observed",
        "extrapolation": extrapolation,
        "invalid": invalid,
        "confirmation_id": confirmation_id,
    }


def _request_snapshot(request: TaskRequest, data_context: dict[str, Any]) -> dict[str, Any]:
    return {
        "question": request.question,
        "task_type": "data_analysis",
        "method": CURVE_FIT,
        "dataset_ids": list(request.dataset_ids),
        "paper_ids": list(request.paper_ids),
        "experiment_info_ids": list(request.experiment_info_ids),
        "variable_mappings": [
            dict(item) for item in request.variable_mappings if isinstance(item, dict)
        ],
        "data_context": _plain(data_context),
        "unit_conversions": [
            dict(item) for item in request.unit_conversions if isinstance(item, dict)
        ],
        "fit_options": _public_options(request.fit_options),
        "user_id": request.user_id,
    }


def _public_options(fit_options: dict[str, Any] | None) -> dict[str, Any]:
    options = dict(fit_options or {})
    return {key: _plain(options[key]) for key in _FIT_OPTION_KEYS if key in options}


def _fingerprint_parts(
    *,
    context: BoxContext,
    request: TaskRequest,
    mappings: Sequence[VariableMapping],
    tables: Sequence[DatasetTable],
    records: Sequence[ExperimentInfo],
    fit_options: dict[str, Any],
    data_context: dict[str, Any],
    fit_mode: str,
    grouping: dict[str, Any] | None,
    fit_range: dict[str, Any],
    unit_plan: dict[str, Any],
    model: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema": "fit-preflight/1.0",
        "box_id": context.box_id,
        "model": model.get("name"),
        "fit_mode": fit_mode,
        "dataset_ids": sorted(request.dataset_ids),
        "paper_ids": sorted(request.paper_ids),
        # Explicit experiment ids are inputs; auto-extracted cards are bound by
        # content digest below because their per-call ids are not stable.
        "experiment_info_ids": sorted(request.experiment_info_ids),
        "mappings": _mapping_payload(mappings),
        "fit_options": _public_options(fit_options),
        "unit_conversions": [
            dict(item) for item in request.unit_conversions if isinstance(item, dict)
        ],
        "data_context": _plain(data_context),
        "datasets": [_dataset_version(table) for table in tables],
        "papers": _paper_versions(records, None),
        "experiments": [
            {"paper_id": item["paper_id"], "digest": item["digest"]}
            for item in sorted(
                (_experiment_version(record) for record in records),
                key=lambda item: (str(item.get("paper_id") or ""), item["digest"]),
            )
        ],
        "grouping": _plain(grouping) if grouping else None,
        "fit_range": {
            "x_min": fit_range.get("x_min"),
            "x_max": fit_range.get("x_max"),
            "requested": fit_range.get("requested"),
        },
        "unit_plan": _plain(unit_plan),
        "code": "task-5.5",
    }


def _dataset_version(table: DatasetTable) -> dict[str, Any]:
    digest = hashlib.sha256()
    for row in table.rows:
        digest.update(
            json.dumps(row, ensure_ascii=False, sort_keys=True).encode("utf-8")
        )
        digest.update(b"\n")
    return {
        "dataset_id": table.dataset.id,
        "updated_at": table.dataset.updated_at,
        "data_ref": table.dataset.data_ref,
        "row_count": table.dataset.row_count,
        "row_digest": digest.hexdigest(),
        "columns": [
            {
                "name": column.get("name"),
                "display_name": column.get("display_name"),
                "data_type": column.get("data_type"),
                "unit": column.get("unit"),
                "review_status": column.get("review_status"),
            }
            for column in table.dataset.columns
        ],
    }


def _experiment_version(record: ExperimentInfo) -> dict[str, Any]:
    payload = record.to_dict()
    # Auto-extraction may create a fresh record id on the confirmation rebuild;
    # the fingerprint must bind the extracted content, not that per-call id.
    for key in ("id", "created_at", "updated_at"):
        payload.pop(key, None)
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {
        "experiment_info_id": record.id,
        "paper_id": record.paper_id,
        "updated_at": record.updated_at,
        "digest": digest,
    }


def _paper_versions(
    records: Sequence[ExperimentInfo], broker: EvidenceBroker | None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        if not record.paper_id or record.paper_id in seen:
            continue
        seen.add(record.paper_id)
        paper = broker.paper(record.paper_id) if broker else None
        out.append(
            {
                "paper_id": record.paper_id,
                "updated_at": paper.updated_at if paper else None,
            }
        )
    return out


def _evidence_ids(checks: Sequence[FitCheck]) -> list[str]:
    out: list[str] = []
    for check in checks:
        for evidence_id in check.evidence_ids:
            if evidence_id not in out:
                out.append(evidence_id)
    return out


_CONDITION_TEXT_RE = re.compile(
    r"材料|吸附剂|样品|样本|material|adsorbent|sample", re.IGNORECASE
)


def _is_condition_column(column: dict[str, Any]) -> bool:
    if str(column.get("role")) == "identifier":
        return False
    if column.get("data_type") in ("number", "mixed", "category"):
        return True
    return bool(
        _CONDITION_TEXT_RE.search(
            str(column.get("display_name") or column.get("name") or "")
        )
    )


def _values_text(values: Sequence[Any]) -> str:
    if len(values) > 6:
        return "、".join(str(item) for item in values[:6]) + "…"
    return "、".join(str(item) for item in values)


def _in_range(value: float, x_min: Any, x_max: Any) -> bool:
    if x_min is not None and value < float(x_min):
        return False
    if x_max is not None and value > float(x_max):
        return False
    return True


def _table_for(tables: Sequence[DatasetTable], dataset_id: str) -> DatasetTable:
    for table in tables:
        if table.dataset.id == dataset_id:
            return table
    raise KeyError(dataset_id)


def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def _canonical(payload: Any) -> str:
    return json.dumps(
        _plain(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
