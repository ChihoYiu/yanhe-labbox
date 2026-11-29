"""``data_analysis``: contract section 9 objects and the handler that fills them.

The handler's job order is the safety order: prove the dataset is in this box, prove
the variable mapping points at real columns, prove the data can carry the requested
method, and only then call :mod:`labbox.tasks.statistics`. Every number in the result
comes out of that module, never out of a language model, and a refused analysis
returns an empty ``data`` with the missing items instead of a plausible-looking
estimate.

Two refusals are worth spelling out because they are the ones a model would happily
get wrong:

* one conclusion across datasets measured in different units or under different
  conditions — which comes back as ``separate_analysis``: each group's own numbers, and
  the reason they cannot be merged;
* ``curve_fit`` is not executed here at all. It is delegated to task 5.5's
  :mod:`labbox.tasks.fit`, which checks for raw observations and obtains a
  fingerprint-bound confirmation before calling the statistics module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.boxscope.context import BoxContext
from labbox.parsing.models import (
    SCHEMA_VERSION,
    ProcessingStatus,
    ReviewStatus,
    new_id,
    utc_now,
)

from .datasets import DatasetStore, column_unit, find_column, numeric_column
from .errors import (
    TASK_ANALYSIS_PRECONDITION_FAILED,
    TASK_COLUMN_NOT_FOUND,
    TASK_DATASET_NOT_IN_BOX,
    TASK_VARIABLE_MAPPING_INCOMPLETE,
    TaskError,
)
from .evidence import EvidenceBroker
from .models import NeedsInput, TaskRequest, TaskResult
from .statistics import (
    MIN_POINTS_FOR_FIT,
    describe,
    group_values,
    welch_compare,
)

SUMMARY = "data_summary"
COMPARABILITY_CHECK = "comparability_check"
CURVE_FIT = "curve_fit"
SEPARATE_ANALYSIS = "separate_analysis"
PAPER_COMPARISON = "paper_comparison"
GROUP_COMPARISON = "group_comparison"

# Section 9's `analysis_type`, plus `group_comparison` for the two-sample comparison a
# user actually asks for (registered in section 13).
ANALYSIS_TYPES = (
    SUMMARY,
    COMPARABILITY_CHECK,
    CURVE_FIT,
    SEPARATE_ANALYSIS,
    PAPER_COMPARISON,
    GROUP_COMPARISON,
)

METHOD_LABELS = {
    SUMMARY: "描述统计",
    GROUP_COMPARISON: "分组比较",
    SEPARATE_ANALYSIS: "分组分别分析",
    CURVE_FIT: "线性拟合",
    COMPARABILITY_CHECK: "可比性检查",
    PAPER_COMPARISON: "跨论文比较",
}

# The dataset-boundary roles a mapping entry may name. `role` is the one addition to
# section 9's `VariableMapping`, which lists the minimum a mapping must carry.
MAPPING_ROLES = ("x", "y", "group", "value")


@dataclass
class VariableMapping:
    """Contract section 9: one data column bound to a role in the analysis."""

    dataset_id: str
    column_name: str
    standard_name: str | None = None
    dataset_unit: str | None = None
    paper_variable_name: str | None = None
    paper_unit: str | None = None
    review_status: str = ReviewStatus.PENDING.value
    role: str = "value"
    data_type: str | None = None

    @property
    def confirmed(self) -> bool:
        return self.review_status == ReviewStatus.CONFIRMED.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "column_name": self.column_name,
            "standard_name": self.standard_name,
            "dataset_unit": self.dataset_unit,
            "paper_variable_name": self.paper_variable_name,
            "paper_unit": self.paper_unit,
            "review_status": self.review_status,
            "role": self.role,
            "data_type": self.data_type,
        }


@dataclass
class ChartSpec:
    """Contract section 9: a chart the UI can draw, with axis units and provenance.

    Task 5.6 adds the fields a reader needs to answer "what exactly was drawn":
    the usable point count, the actual x/y range, the filters and exclusions, what
    happened to missing cells, and which datasets/papers/cards supplied each
    series. They are all optional, so a chart saved by an earlier task still loads.
    """

    chart_type: str
    title: str
    x_axis: dict[str, Any]
    y_axis: dict[str, Any]
    series: list[dict[str, Any]] = field(default_factory=list)
    unit: str | None = None
    data_ref: str | None = None
    description: str | None = None
    data_range: dict[str, Any] | None = None
    filters: list[dict[str, Any]] = field(default_factory=list)
    missing_handling: dict[str, Any] | None = None
    point_count: int | None = None
    sources: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "chart_type": self.chart_type,
            "title": self.title,
            "x_axis": dict(self.x_axis),
            "y_axis": dict(self.y_axis),
            "series": [dict(item) for item in self.series],
            "unit": self.unit,
            "data_ref": self.data_ref,
            "description": self.description,
            "data_range": dict(self.data_range) if self.data_range else None,
            "filters": [dict(item) for item in self.filters],
            "missing_handling": (
                dict(self.missing_handling) if self.missing_handling else None
            ),
            "point_count": self.point_count,
            "sources": [dict(item) for item in self.sources],
            "notes": list(self.notes),
        }


@dataclass
class AnalysisResult:
    """Contract section 9: one persisted analysis, its inputs and its numbers."""

    id: str
    box_id: str
    title: str
    analysis_type: str
    schema_version: str = SCHEMA_VERSION
    dataset_ids: list[str] = field(default_factory=list)
    paper_ids: list[str] = field(default_factory=list)
    experiment_info_ids: list[str] = field(default_factory=list)
    variable_mappings: list[VariableMapping] = field(default_factory=list)
    comparability_status: str | None = None
    method: str | None = None
    summary: str | None = None
    metrics: list[dict[str, Any]] = field(default_factory=list)
    charts: list[ChartSpec] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    comparison_dimensions: list[dict[str, Any]] = field(default_factory=list)
    # Task 5.4: one row per audited item (variable meaning, unit, condition,
    # method, sample scope). Optional so existing analyses load unchanged.
    comparability_checks: list[dict[str, Any]] = field(default_factory=list)
    # Task 5.5: fit gating. `fit_state` is deliberately separate from
    # `processing_status`: waiting for a user decision is not "computing", and a
    # blocked fit is not an empty successful analysis. All fields are optional so
    # analyses saved before task 5.5 load unchanged.
    fit_state: str | None = None
    fit_preflight: dict[str, Any] | None = None
    fit_confirmation: dict[str, Any] | None = None
    fit_fingerprint: str | None = None
    # Task 5.7: when sources cannot be merged, each independently analysed group
    # keeps its own provenance, conditions, statistics, charts and fit state.
    # `separation_reasons` records the observed differences between groups (never a
    # guess) and `required_information` lists what would be needed before a future
    # merge or fit. Optional so earlier analyses load unchanged.
    analysis_groups: list[dict[str, Any]] = field(default_factory=list)
    separation_reasons: list[dict[str, Any]] = field(default_factory=list)
    required_information: list[dict[str, Any]] = field(default_factory=list)
    processing_status: str = ProcessingStatus.COMPLETED.value
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.analysis_type not in ANALYSIS_TYPES:
            raise ValueError(f"未知的 AnalysisResult.analysis_type：{self.analysis_type!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "box_id": self.box_id,
            "title": self.title,
            "analysis_type": self.analysis_type,
            "dataset_ids": list(self.dataset_ids),
            "paper_ids": list(self.paper_ids),
            "experiment_info_ids": list(self.experiment_info_ids),
            "variable_mappings": [item.to_dict() for item in self.variable_mappings],
            "comparability_status": self.comparability_status,
            "method": self.method,
            "summary": self.summary,
            "metrics": [dict(item) for item in self.metrics],
            "charts": [item.to_dict() for item in self.charts],
            "limitations": list(self.limitations),
            "warnings": list(self.warnings),
            "evidence_ids": list(self.evidence_ids),
            "comparison_dimensions": [dict(item) for item in self.comparison_dimensions],
            "comparability_checks": [dict(item) for item in self.comparability_checks],
            "fit_state": self.fit_state,
            "fit_preflight": dict(self.fit_preflight) if self.fit_preflight else None,
            "fit_confirmation": dict(self.fit_confirmation) if self.fit_confirmation else None,
            "fit_fingerprint": self.fit_fingerprint,
            "analysis_groups": [dict(item) for item in self.analysis_groups],
            "separation_reasons": [dict(item) for item in self.separation_reasons],
            "required_information": [dict(item) for item in self.required_information],
            "processing_status": self.processing_status,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AnalysisResult":
        return cls(
            id=raw.get("id") or new_id(),
            box_id=raw["box_id"],
            title=raw.get("title", ""),
            analysis_type=raw.get("analysis_type", SUMMARY),
            schema_version=raw.get("schema_version", SCHEMA_VERSION),
            dataset_ids=list(raw.get("dataset_ids") or []),
            paper_ids=list(raw.get("paper_ids") or []),
            experiment_info_ids=list(raw.get("experiment_info_ids") or []),
            variable_mappings=[
                VariableMapping(**{
                    key: value
                    for key, value in item.items()
                    if key in VariableMapping.__dataclass_fields__
                })
                for item in raw.get("variable_mappings") or []
            ],
            comparability_status=raw.get("comparability_status"),
            method=raw.get("method"),
            summary=raw.get("summary"),
            metrics=[dict(item) for item in raw.get("metrics") or []],
            charts=[
                ChartSpec(**{
                    key: value
                    for key, value in item.items()
                    if key in ChartSpec.__dataclass_fields__
                })
                for item in raw.get("charts") or []
            ],
            limitations=list(raw.get("limitations") or []),
            warnings=list(raw.get("warnings") or []),
            evidence_ids=list(raw.get("evidence_ids") or []),
            comparison_dimensions=[dict(item) for item in raw.get("comparison_dimensions") or []],
            comparability_checks=[dict(item) for item in raw.get("comparability_checks") or []],
            fit_state=raw.get("fit_state"),
            fit_preflight=dict(raw["fit_preflight"]) if raw.get("fit_preflight") else None,
            fit_confirmation=(
                dict(raw["fit_confirmation"]) if raw.get("fit_confirmation") else None
            ),
            fit_fingerprint=raw.get("fit_fingerprint"),
            analysis_groups=[dict(item) for item in raw.get("analysis_groups") or []],
            separation_reasons=[dict(item) for item in raw.get("separation_reasons") or []],
            required_information=[dict(item) for item in raw.get("required_information") or []],
            processing_status=raw.get("processing_status", ProcessingStatus.COMPLETED.value),
            created_at=raw.get("created_at", utc_now()),
        )


class AnalysisStore:
    """Analyses by id, handed out only inside the box that owns them."""

    def __init__(self) -> None:
        self._items: dict[str, AnalysisResult] = {}

    def add(self, result: AnalysisResult) -> str:
        if not result.box_id:
            raise ValueError("分析结果缺少 box_id：每条结果必须属于一个课题盒子")
        self._items[result.id] = result
        return result.id

    def get(self, analysis_id: str, box_id: str) -> AnalysisResult | None:
        item = self._items.get(analysis_id)
        if item is None or item.box_id != box_id:
            return None
        return item

    def list(self, box_id: str) -> list[AnalysisResult]:
        return sorted(
            (item for item in self._items.values() if item.box_id == box_id),
            key=lambda item: item.created_at,
        )

    def __len__(self) -> int:
        return len(self._items)

    def export(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "analyses": [item.to_dict() for item in self._items.values()],
        }

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "AnalysisStore":
        store = cls()
        for raw in payload.get("analyses", []):
            store.add(AnalysisResult.from_dict(raw))
        return store


def run_data_analysis(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    datasets: DatasetStore,
    experiments: Any = None,
    store: AnalysisStore | None = None,
    persist: bool = True,
) -> TaskResult:
    """Run one ``data_analysis`` task, or refuse it with what is missing.

    ``curve_fit`` never reaches the plain analysis path: task 5.5's gate has to
    prove the data are raw observations, check the model and conditions, and obtain
    a confirmation bound to a fingerprint before :func:`statistics.linear_fit` may
    be called.
    """

    method = request.method or SUMMARY
    if method == CURVE_FIT:
        from .fit import run_curve_fit

        return run_curve_fit(
            request,
            context=context,
            broker=broker,
            datasets=datasets,
            experiments=experiments,
            analyses=store,
            store=store,
            persist=persist,
        )
    if method == SEPARATE_ANALYSIS:
        from .separate import run_separate_analysis

        return run_separate_analysis(
            request,
            context=context,
            broker=broker,
            datasets=datasets,
            experiments=experiments,
            analyses=store,
            store=store,
            persist=persist,
        )

    tables = []
    for dataset_id in request.dataset_ids:
        table = datasets.get(dataset_id, context.box_id)
        if table is None:
            return TaskResult.refused(
                task_type="data_analysis",
                box_id=context.box_id,
                error=_error(
                    TASK_DATASET_NOT_IN_BOX,
                    {"dataset_id": dataset_id, "box_id": context.box_id},
                ),
                request_id=request.request_id,
            )
        tables.append(table)

    mappings, mapping_problems = _mapping_objects(request.variable_mappings, tables)
    if mapping_problems:
        return _refused(request, mapping_problems, TASK_VARIABLE_MAPPING_INCOMPLETE)

    checks: list[dict[str, Any]] = []
    values_by_role: dict[str, list[float]] = {}
    notes: list[str] = []
    for role, mapping in _role_map(mappings).items():
        table = next(item for item in tables if item.dataset.id == mapping.dataset_id)
        column = find_column(table.dataset, mapping.column_name)
        if column is None:  # pragma: no cover - guarded by resolve_mappings
            return _refused(
                request,
                [
                    NeedsInput(
                        field=f"variable_mappings.{role}",
                        prompt=f"列「{mapping.column_name}」已不在数据集中，请重新选择。",
                        reason="列已被删除或数据集被替换",
                        task_type="data_analysis",
                    )
                ],
                TASK_COLUMN_NOT_FOUND,
            )
        # A numeric column is required where a statistic is computed (value/y).
        # An x column may be datetime or category when the request is a summary:
        # it then supplies the chart's horizontal axis, not a statistic.
        if role in ("value", "y") and column.get("data_type") not in ("number", "mixed"):
            return _refused(
                request,
                [
                    NeedsInput(
                        field=f"variable_mappings.{role}",
                        prompt=f"列「{mapping.column_name}」被识别为 {column.get('data_type')}，"
                        "不能作为数值参与统计；请确认列类型或改选数值列。",
                        reason="变量数据类型不符",
                        task_type="data_analysis",
                    )
                ],
                TASK_ANALYSIS_PRECONDITION_FAILED,
            )
        if role in ("value", "x", "y"):
            if column.get("data_type") in ("number", "mixed"):
                numbers, column_notes = numeric_column(table, column)
                notes.extend(column_notes)
            else:
                numbers = []
            values_by_role[role] = numbers
            checks.append(
                {
                    "role": role,
                    "column_name": mapping.column_name,
                    "unit": column_unit(column),
                    "numeric_count": len(numbers),
                    "data_type": column.get("data_type"),
                }
            )
        else:
            labels = _labels(table, column)
            checks.append(
                {"role": "group", "column_name": mapping.column_name, "levels": len(labels)}
            )

    preflight = _preflight(method, values_by_role, tables, mappings, checks)
    if preflight:
        return _refused(request, preflight, TASK_ANALYSIS_PRECONDITION_FAILED)

    computed = _compute(method, tables, mappings, values_by_role)
    chart_warnings = list(computed.get("chart_warnings") or [])
    unsupported = list((computed.get("chart_plan") or {}).get("unsupported") or [])
    if unsupported:
        chart_warnings.append(
            "图表字段组合不可用（"
            + "、".join(dict.fromkeys(str(item) for item in unsupported))
            + "），请调整变量映射后重试。"
        )
    warnings = list(
        dict.fromkeys(
            _analysis_warnings(method, tables, mappings, checks, computed)
            + notes
            + chart_warnings
        )
    )
    result = AnalysisResult(
        id=new_id(),
        box_id=context.box_id,
        title=_title(request, method, tables),
        analysis_type=computed["analysis_type"],
        dataset_ids=[item.dataset.id for item in tables],
        variable_mappings=mappings,
        comparability_status=computed["comparability_status"],
        method=method,
        summary=computed["summary"],
        metrics=computed["metrics"],
        charts=computed["charts"],
        limitations=computed["limitations"] + _unconfirmed_limitations(mappings),
        warnings=warnings,
        evidence_ids=[],
        processing_status=(
            ProcessingStatus.PARTIAL.value if warnings else ProcessingStatus.COMPLETED.value
        ),
    )
    if persist and store is not None:
        store.add(result)

    data = {
        "analysis": result.to_dict(),
        "analysis_id": result.id,
        "method": method,
        "method_label": METHOD_LABELS.get(method, method),
        "input_checks": {
            "datasets": [item.dataset.name for item in tables],
            "columns": checks,
            "non_numeric_notes": notes,
        },
        "charts": [
            {
                "chart_type": chart.chart_type,
                "title": chart.title,
                "point_count": chart.point_count,
                "data_ref": chart.data_ref,
                "sources": list(chart.sources),
            }
            for chart in result.charts
        ],
        "chart_plan": dict(computed.get("chart_plan") or {}),
        "computed_by": "labbox.tasks.statistics",
    }
    return TaskResult.ok(
        task_type="data_analysis",
        box_id=context.box_id,
        status=_status(result),
        data=data,
        answer=computed["summary"],
        request_id=request.request_id,
        warnings=warnings,
    )


# --- internals ---------------------------------------------------------------


def _mapping_objects(
    raw_mappings: Sequence[dict[str, Any]], tables: Sequence[Any]
) -> tuple[list[VariableMapping], list[NeedsInput]]:
    out: list[VariableMapping] = []
    problems: list[NeedsInput] = []
    by_id = {item.dataset.id: item for item in tables}
    for raw in raw_mappings:
        role = str(raw.get("role") or "value")
        dataset_id = str(raw.get("dataset_id") or "")
        table = by_id.get(dataset_id)
        if table is None and not dataset_id and len(tables) == 1:
            # A mapping that omits dataset_id when only one table is in scope is
            # unambiguous; resolving it here is not a guess about another dataset.
            table = tables[0]
        column_name = str(raw.get("column_name") or "")
        if table is None:
            problems.append(
                NeedsInput(
                    field=f"variable_mappings.{role}",
                    prompt="变量映射指向的数据集不在本次分析范围内，请重新选择。",
                    reason="映射与请求的数据集不一致",
                    task_type="data_analysis",
                )
            )
            continue
        column = find_column(table.dataset, column_name)
        if column is None:
            problems.append(
                NeedsInput(
                    field=f"variable_mappings.{role}",
                    prompt=f"数据集中找不到列「{column_name}」，请从列列表中选择。",
                    reason="列名不存在",
                    task_type="data_analysis",
                    options=[
                        {
                            "kind": "column",
                            "dataset_id": table.dataset.id,
                            "column_name": item.get("name"),
                            "label": str(item.get("display_name") or item.get("name")),
                            "unit": item.get("unit"),
                        }
                        for item in table.dataset.columns
                    ],
                )
            )
            continue
        out.append(
            VariableMapping(
                dataset_id=table.dataset.id,
                column_name=str(column.get("name")),
                standard_name=str(raw.get("standard_name") or column.get("display_name") or column.get("name")),
                dataset_unit=str(
                    raw.get("dataset_unit") or column_unit(column) or ""
                ).strip()
                or None,
                paper_variable_name=raw.get("paper_variable_name"),
                paper_unit=raw.get("paper_unit"),
                review_status=str(
                    raw.get("review_status")
                    if raw.get("review_status") in tuple(item.value for item in ReviewStatus)
                    else ReviewStatus.PENDING.value
                ),
                role=role,
                data_type=column.get("data_type"),
            )
        )
    return out, problems


def _role_map(mappings: Iterable[VariableMapping]) -> dict[str, VariableMapping]:
    out: dict[str, VariableMapping] = {}
    for mapping in mappings:
        out.setdefault(mapping.role, mapping)
    return out


def _labels(table: Any, column: dict[str, Any]) -> list[str]:
    name = str(column.get("name"))
    seen: list[str] = []
    for row in table.rows:
        value = str(row.get(name, "")).strip()
        if value and value not in seen:
            seen.append(value)
    return seen


def _preflight(
    method: str,
    values_by_role: dict[str, list[float]],
    tables: Sequence[Any],
    mappings: Sequence[VariableMapping],
    checks: Sequence[dict[str, Any]],
) -> list[NeedsInput]:
    """The conditions under which computing would be speculation, not analysis."""

    problems: list[NeedsInput] = []
    dataset_ids = {item.dataset_id for item in mappings}
    roles = _role_map(mappings)
    if method in (GROUP_COMPARISON, SEPARATE_ANALYSIS) and len(dataset_ids) > 1:
        problems.append(
            NeedsInput(
                field="dataset_ids",
                prompt="分组比较目前只在单个数据集内进行；跨数据集比较请先确认各列的单位与条件是否同一量，"
                "或改为分别描述。",
                reason="跨数据集比较需要已确认的单位映射",
                task_type="data_analysis",
            )
        )
    if method == CURVE_FIT:
        if len(dataset_ids) > 1:
            problems.append(
                NeedsInput(
                    field="variable_mappings",
                    prompt="拟合的 x 与 y 需来自同一个数据集；跨数据集配对行需要你先确认对齐方式。",
                    reason="跨数据集行对齐未确认",
                    task_type="data_analysis",
                )
            )
        points = min(len(values_by_role.get("x", [])), len(values_by_role.get("y", [])))
        if points < MIN_POINTS_FOR_FIT:
            problems.append(
                NeedsInput(
                    field="rows",
                    prompt=f"线性拟合至少需要 {MIN_POINTS_FOR_FIT} 组有效数据点，当前配对到 {points} 组；"
                    "请确认数据是否完整，或补充数据后重试。",
                    reason="数据点不足",
                    task_type="data_analysis",
                )
            )
        distinct_x = len(set(values_by_role.get("x", [])))
        if distinct_x < 2:
            problems.append(
                NeedsInput(
                    field="variable_mappings.x",
                    prompt="自变量列的取值全部相同，无法拟合斜率；请改选一列有多个取值的自变量。",
                    reason="自变量没有变化",
                    task_type="data_analysis",
                )
            )
        x_unit, y_unit = _units_for(mappings, ("x", "y"))
        if x_unit and y_unit and _same_family(x_unit, y_unit) is False:
            problems.append(
                NeedsInput(
                    field="variable_mappings.unit",
                    prompt=f"x 轴单位 {x_unit} 与 y 轴单位 {y_unit} 不是同一类量，请确认要拟合的关系。",
                    reason="单位量纲不一致",
                    task_type="data_analysis",
                )
            )
    if method in (GROUP_COMPARISON, SEPARATE_ANALYSIS):
        groups = int(next((item.get("levels", 0) for item in checks if item.get("role") == "group"), 0))
        if groups < 2:
            problems.append(
                NeedsInput(
                    field="variable_mappings.group",
                    prompt="分组比较至少需要两个组别，当前分组列只有一个取值；请改选分组列或补充数据。",
                    reason="组别不足",
                    task_type="data_analysis",
                )
            )
        if "group" not in roles or not (roles.get("y") or roles.get("value")):
            problems.append(
                NeedsInput(
                    field="variable_mappings",
                    prompt="分组比较需要同时指定分组列与数值列。",
                    reason="变量映射不完整",
                    task_type="data_analysis",
                )
            )
    if method == SUMMARY and not any(values_by_role.values()):
        problems.append(
            NeedsInput(
                field="variable_mappings.value",
                prompt="所选列里没有可用的数值，请确认列名与数据内容。",
                reason="没有数值型数据",
                task_type="data_analysis",
            )
        )
    return problems


def _units_for(mappings: Iterable[VariableMapping], roles: Sequence[str]) -> tuple[str | None, str | None]:
    found = {item.role: item.dataset_unit for item in mappings}
    return found.get(roles[0]), found.get(roles[1])


_AMOUNT_FAMILIES = {
    "mass": ("g", "kg", "mg", "µg", "ug", "t"),
    "volume": ("l", "ml", "µl", "ul", "cm3", "m3"),
    "concentration": ("mol/l", "mmol/l", "mg/l", "µg/l", "g/l", "mg/ml"),
    "time": ("s", "min", "h", "d"),
    "temperature": ("°c", "k", "℃"),
    "percent": ("%",),
}


def _same_family(left: str, right: str) -> bool | None:
    """``None`` when a unit is unknown, so an unknown never means "safe to compare"."""

    def family(unit: str) -> str | None:
        cleaned = unit.strip().lower().replace("·", "/").replace("^-1", "/l")
        for name, members in _AMOUNT_FAMILIES.items():
            if cleaned in {member.lower() for member in members}:
                return name
        return None

    left_family, right_family = family(left), family(right)
    if left_family is None or right_family is None:
        return None
    return left_family == right_family


def _compute(
    method: str,
    tables: Sequence[Any],
    mappings: Sequence[VariableMapping],
    values_by_role: dict[str, list[float]],
) -> dict[str, Any]:
    roles = _role_map(mappings)
    value_mapping = roles.get("y") or roles.get("value")
    unit = value_mapping.dataset_unit if value_mapping else None

    if method == CURVE_FIT:
        # The only fit path is labbox.tasks.fit, which enforces the preflight and
        # confirmation gate. Reaching this branch would mean the gate was bypassed.
        raise RuntimeError("curve_fit 必须经过 labbox.tasks.fit 的预检查与确认")

    if method in (GROUP_COMPARISON, SEPARATE_ANALYSIS):
        table = next(item for item in tables if item.dataset.id == value_mapping.dataset_id)
        grouped = group_values(
            table.rows,
            group_column=roles["group"].column_name,
            value_column=value_mapping.column_name,
        )
        labels = sorted(grouped)
        metrics: list[dict[str, Any]] = []
        for label in labels:
            stats = describe(grouped[label])
            for name, value in stats.items():
                metrics.append(
                    {
                        "name": f"{name}",
                        "value": value,
                        "unit": value_mapping.dataset_unit if name != "n" else None,
                        "dataset_id": table.dataset.id,
                        "group": label,
                    }
                )
        tests: list[dict[str, Any]] = []
        for index, left in enumerate(labels):
            for right in labels[index + 1 :]:
                try:
                    outcome = welch_compare(grouped[left], grouped[right])
                except ValueError as exc:
                    tests.append({"left": left, "right": right, "error": str(exc)})
                    continue
                outcome["left"] = left
                outcome["right"] = right
                outcome["unit"] = value_mapping.dataset_unit
                tests.append(outcome)
                metrics.append(
                    {
                        "name": f"difference({left}-{right})",
                        "value": outcome["difference"],
                        "unit": value_mapping.dataset_unit,
                        "dataset_id": table.dataset.id,
                        "group": f"{left} vs {right}",
                    }
                )
                if outcome.get("p_value") is not None:
                    metrics.append(
                        {
                            "name": f"p_value({left}-{right})",
                            "value": outcome["p_value"],
                            "unit": None,
                            "dataset_id": table.dataset.id,
                            "test": "welch_t_test",
                            "group": f"{left} vs {right}",
                        }
                    )
        from .charts import build_observation_charts

        chart_outcome = build_observation_charts(
            tables, mappings, title_prefix="分组比较", goal="group_compare"
        )
        charts = list(chart_outcome.charts)
        all_values = [value for label in labels for value in grouped[label]]
        charts.append(
            ChartSpec(
                chart_type="group_boxplot",
                title=(
                    f"{value_mapping.standard_name}（"
                    f"{value_mapping.dataset_unit or '单位未记录'}）按 "
                    f"{roles['group'].standard_name} 分组的分布"
                ),
                x_axis={
                    "name": roles["group"].standard_name,
                    "label": roles["group"].standard_name,
                    "field": roles["group"].column_name,
                    "unit": None,
                    "data_type": roles["group"].data_type,
                    "role": "group",
                },
                y_axis={
                    "name": value_mapping.standard_name,
                    "label": value_mapping.standard_name,
                    "field": value_mapping.column_name,
                    "unit": value_mapping.dataset_unit,
                    "data_type": value_mapping.data_type,
                    "role": "value",
                },
                series=[
                    {
                        "label": label,
                        "dataset_id": table.dataset.id,
                        "dataset_name": table.dataset.name,
                        "source_type": "dataset",
                        "values": grouped[label],
                        "n": len(grouped[label]),
                        "mean": describe(grouped[label])["mean"],
                        "sd": describe(grouped[label])["sd"],
                        "unit": value_mapping.dataset_unit,
                        "value_range": [
                            describe(grouped[label])["min"],
                            describe(grouped[label])["max"],
                        ],
                        "kind": "observed",
                        "observation_type": "raw_observations",
                        "x_column": roles["group"].column_name,
                        "y_column": value_mapping.column_name,
                    }
                    for label in labels
                ],
                unit=value_mapping.dataset_unit,
                data_ref=table.dataset.data_ref,
                description=(
                    f"箱线图：{describe(all_values)['n']} 个有效观测按"
                    f"「{roles['group'].standard_name}」分组；"
                    "每组的样本量、均值与标准差写在 series 中。"
                ),
                data_range={
                    "x": labels,
                    "y": [
                        describe(all_values)["min"],
                        describe(all_values)["max"],
                    ],
                    "y_unit": value_mapping.dataset_unit,
                },
                point_count=sum(len(grouped[label]) for label in labels),
                sources=[
                    {
                        "source_type": "dataset",
                        "source_id": table.dataset.id,
                        "dataset_id": table.dataset.id,
                        "label": table.dataset.name,
                        "data_ref": table.dataset.data_ref,
                        "columns": [
                            roles["group"].column_name,
                            value_mapping.column_name,
                        ],
                    }
                ],
                notes=[
                    "箱线图不剔除异常点；非数值或缺失单元格不进入分组统计。",
                ],
            )
        )
        head = "；".join(
            f"{label}: mean={describe(grouped[label])['mean']}±{describe(grouped[label])['sd']} "
            f"(n={describe(grouped[label])['n']})"
            for label in labels
        )
        significance = _significance_note(tests)
        summary = (
            f"按「{roles['group'].standard_name}」分组统计 {value_mapping.standard_name}"
            f"（{value_mapping.dataset_unit or '单位未记录'}）：{head}。{significance}"
        )
        limitations = [
            "组间比较使用 Welch t 检验，不假设两组方差相等；未对多重比较做校正。",
            f"每组样本量最小为 {min(len(grouped[label]) for label in labels)}，"
            "小样本下 p 值只作参考。",
        ]
        comparable = _groups_comparable(table, roles["group"], value_mapping)
        return {
            "analysis_type": method,
            "comparability_status": "comparable" if comparable else "needs_confirmation",
            "summary": summary,
            "metrics": metrics,
            "charts": charts,
            "limitations": limitations + list(chart_outcome.limitations),
            "chart_warnings": list(chart_outcome.warnings),
            "chart_plan": chart_outcome.plan,
            "tests": tests,
        }

    metrics = []
    # One mapping per role actually supplied the values; reporting every mapping
    # that shares a role would label the first column's numbers with another
    # column's name.
    statable = [
        mapping
        for role, mapping in _role_map(mappings).items()
        if values_by_role.get(role)
    ]
    for mapping in statable:
        table = next(item for item in tables if item.dataset.id == mapping.dataset_id)
        numbers = values_by_role.get(mapping.role, [])
        for name, value in describe(numbers).items():
            metrics.append(
                {
                    "name": f"{mapping.standard_name}.{name}",
                    "value": value,
                    "unit": mapping.dataset_unit if name != "n" else None,
                    "dataset_id": mapping.dataset_id,
                }
            )
    parts = "；".join(
        f"{mapping.standard_name}（{mapping.dataset_unit or '单位未记录'}）："
        f"n={_metric(metrics, mapping, 'n')}，mean={_metric(metrics, mapping, 'mean')}，"
        f"sd={_metric(metrics, mapping, 'sd')}"
        for mapping in statable
    )
    from .charts import build_observation_charts

    chart_outcome = build_observation_charts(
        tables, mappings, title_prefix="数据摘要", goal="summary"
    )
    limitations = [
        "统计只覆盖所选列的现有行，未对缺失值或异常值做处理。",
        *chart_outcome.limitations,
    ]
    if len({item.dataset_unit for item in mappings if item.dataset_unit}) > 1:
        limitations.append(
            "不同单位的数值列分别作图，没有合并在同一坐标轴；单位换算需另行确认。"
        )
    return {
        "analysis_type": SUMMARY,
        "comparability_status": None,
        "summary": f"描述统计：{parts}。" if parts else "描述统计：所选列没有可用数值。",
        "metrics": metrics,
        "charts": chart_outcome.charts,
        "limitations": limitations,
        "chart_warnings": list(chart_outcome.warnings),
        "chart_plan": chart_outcome.plan,
    }


def _metric(metrics: Sequence[dict[str, Any]], mapping: VariableMapping, name: str) -> Any:
    for item in metrics:
        if item.get("name") == f"{mapping.standard_name}.{name}":
            return item.get("value")
    return None


def _ratio_unit(numerator: str | None, denominator: str | None) -> str | None:
    if not numerator or not denominator:
        return numerator
    return f"{numerator}/{denominator}"


def _groups_comparable(table: Any, group: VariableMapping, value: VariableMapping) -> bool:
    """Same column, same unit, same file: the conditions are the dataset's own."""

    return bool(group.dataset_id == value.dataset_id and table.dataset.processing_status in
                (ProcessingStatus.COMPLETED.value, ProcessingStatus.PARTIAL.value))


def _significance_note(tests: Sequence[dict[str, Any]]) -> str:
    parts: list[str] = []
    for test in tests:
        p_value = test.get("p_value")
        if p_value is None:
            continue
        threshold = "差异达到 0.05 水平" if p_value < 0.05 else "差异未达 0.05 显著水平"
        parts.append(
            f"{test['left']} 与 {test['right']} 的均值差 {test['difference']}"
            f"（t={test.get('t_statistic')}, df={test.get('degrees_of_freedom')}, "
            f"p={p_value}），{threshold}"
        )
    return "；".join(parts) + "。" if parts else ""


def _unconfirmed_limitations(mappings: Iterable[VariableMapping]) -> list[str]:
    unconfirmed = [item for item in mappings if not item.confirmed]
    if not unconfirmed:
        return []
    return [
        "变量映射尚未经用户确认（"
        + "、".join(f"{item.role}→{item.column_name}" for item in unconfirmed)
        + "），结论以当前映射为条件。"
    ]


def _same_unit_conflict(tables: Sequence[Any], mappings: Sequence[VariableMapping]) -> str | None:
    units = {
        item.dataset_unit
        for item in mappings
        if item.role in ("value", "y") and item.dataset_unit
    }
    if len(units) > 1:
        return "、".join(sorted(units))
    return None


def _analysis_warnings(
    method: str,
    tables: Sequence[Any],
    mappings: Sequence[VariableMapping],
    checks: Sequence[dict[str, Any]],
    computed: dict[str, Any],
) -> list[str]:
    warnings: list[str] = []
    for table in tables:
        warnings.extend(
            f"数据集「{table.dataset.name}」导入提示：{item}" for item in table.dataset.warnings
        )
    if method == SUMMARY and len({item.dataset_id for item in mappings}) > 1:
        warnings.append("本次分别描述了多个数据集的列，未做跨数据集合并。")
    conflict = _same_unit_conflict(tables, mappings)
    if conflict:
        warnings.append(
            f"参与比较的数值列单位不同（{conflict}），未经确认的换算不用于数值比较，"
            "已改为分别呈现各组报告值。"
        )
    if any(item.get("data_type") == "mixed" for item in checks):
        warnings.append("所选列含混合类型，已排除非数值单元格，请核对这些行。")
    for test in computed.get("tests", []):
        if test.get("error"):
            warnings.append(
                f"组别「{test['left']}」与「{test['right']}」样本量不足，未计算显著性检验："
                f"{test['error']}"
            )
    return warnings


def _status(result: AnalysisResult) -> ProcessingStatus:
    return ProcessingStatus.PARTIAL if result.warnings else ProcessingStatus.COMPLETED


def _title(request: TaskRequest, method: str, tables: Sequence[Any]) -> str:
    names = "、".join(item.dataset.name for item in tables) or "盒子数据"
    return f"{METHOD_LABELS.get(method, method)}：{names}"


def _refused(request: TaskRequest, problems: Sequence[NeedsInput], code: str) -> TaskResult:
    return TaskResult.refused(
        task_type="data_analysis",
        box_id=request.box_id,
        error=_error(code, {"missing": [item.field for item in problems]}, message=None),
        needs_input=list(problems),
        request_id=request.request_id,
    )


def _error(code: str, details: dict[str, Any], message: str | None = None) -> Any:
    return TaskError(code, message=message, details=details).error_info
