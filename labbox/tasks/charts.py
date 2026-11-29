"""Task 5.6 — basic charts with units, range, filters and per-series provenance.

The rule this module implements is "draw what was read, and say what was read":

* chart type follows the variable shape, not the user's wish — paired numbers are
  a scatter, a real time axis is a line in time order, a categorical x is bars;
* every point comes from the full table, never from ``preview_rows``;
* a row with a missing or non-numeric cell is excluded from that pair and counted,
  never silently imputed;
* two units never share one axis — the same mappings in different units become
  two charts with a note, not one chart with a mislabelled axis;
* every series names its dataset (or experiment card), its columns and its unit,
  and every chart carries the actual range, the exclusions and the data reference.

The functions are pure: they take tables and mappings the caller already proved to
be in this box. Nothing here calls a fit. A fit, when one is allowed, draws its
line from :mod:`labbox.tasks.statistics` and reuses these same provenance fields.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Sequence

from .analysis import ChartSpec, VariableMapping
from .datasets import MISSING_MARKERS, DatasetTable, column_unit, find_column

SCATTER = "scatter"
LINE = "line"
BAR = "bar"
GROUPED_BAR = "grouped_bar"
HISTOGRAM = "histogram"
BOXPLOT = "boxplot"
SCATTER_WITH_FIT = "scatter_with_fit"
REPORTED_SUMMARY_BAR = "reported_summary_bar"

# Chart types this module can build from a table. The others are produced by the
# fit/separate modules and share the same provenance fields.
OBSERVATION_CHART_TYPES = (SCATTER, LINE, BAR, GROUPED_BAR, HISTOGRAM)

MISSING_TOKENS = {marker.lower() for marker in MISSING_MARKERS}

MISSING_POLICY = (
    "缺失或无法解析的单元格只从对应的成对点中排除，不插补、不以 0 代替，"
    "排除数量记录在 missing_handling 与 filters 中。"
)

NUMERIC_TYPES = ("number", "mixed")
CATEGORICAL_TYPES = ("category", "text", "datetime")

_THOUSANDS = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


@dataclass
class ChartOutcome:
    """Charts plus what the caller must say about them."""

    charts: list[ChartSpec] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    plan: dict[str, Any] = field(default_factory=dict)

    @property
    def point_count(self) -> int:
        return sum(chart.point_count or 0 for chart in self.charts)

    def extend(self, other: "ChartOutcome") -> "ChartOutcome":
        self.charts.extend(other.charts)
        self.warnings.extend(other.warnings)
        self.limitations.extend(other.limitations)
        self.plan.update(other.plan)
        return self


@dataclass
class _Axis:
    role: str
    mapping: VariableMapping | None
    table: DatasetTable
    column: dict[str, Any]

    @property
    def field(self) -> str:
        return str(self.column.get("name"))

    @property
    def data_type(self) -> str:
        return str(self.column.get("data_type") or "unknown")

    @property
    def unit(self) -> str | None:
        return column_unit(self.column)

    @property
    def label(self) -> str:
        if self.mapping and self.mapping.standard_name:
            return str(self.mapping.standard_name)
        return str(self.column.get("display_name") or self.column.get("name"))

    @property
    def dataset(self) -> Any:
        return self.table.dataset


# --- public entry point ------------------------------------------------------


def build_observation_charts(
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    *,
    title_prefix: str | None = None,
    goal: str | None = None,
    fit_range: dict[str, Any] | None = None,
) -> ChartOutcome:
    """Build the basic charts for one analysis's variables.

    ``goal="fit"`` only changes the wording (the observed points shown next to a
    fit are "原始观测"), never the chart type: a fit does not make categorical data
    pairable, and a missing pairing is reported instead of drawn.
    """

    outcome = ChartOutcome()
    resolved = _resolve(tables, mappings, outcome)
    if not resolved:
        return outcome

    by_dataset: dict[str, list[_Axis]] = {}
    for axis in resolved:
        by_dataset.setdefault(axis.dataset.id, []).append(axis)

    xs = [axis for axis in resolved if axis.role == "x"]
    ys = [axis for axis in resolved if axis.role in ("y", "value")]
    groups = [axis for axis in resolved if axis.role == "group"]

    if not ys:
        outcome.limitations.append("没有可绘制的数值列；请把一列映射为 y 或 value 后再生成图表。")
        outcome.plan["unsupported"] = ["没有数值型因变量"]
        return outcome

    if xs:
        for x_axis in xs:
            for y_axis in ys:
                if x_axis.dataset.id != y_axis.dataset.id:
                    outcome.warnings.append(
                        f"「{x_axis.label}」与「{y_axis.label}」来自不同数据集，"
                        "未确认行对齐前不绘制配对图；请先指定对齐列或分别作图。"
                    )
                    outcome.plan.setdefault("unsupported", []).append(
                        "跨数据集配对需要先确认行对齐"
                    )
                    continue
                group_axis = _group_for(groups, x_axis.dataset.id)
                chartered = _paired_chart(
                    x_axis=x_axis,
                    y_axis=y_axis,
                    group_axis=group_axis,
                    title_prefix=title_prefix,
                    goal=goal,
                    fit_range=fit_range,
                    outcome=outcome,
                )
                if chartered is not None:
                    outcome.charts.append(chartered)
        if not outcome.charts:
            outcome.limitations.append("当前字段组合无法生成配对图；图表要求 x 与 y 来自同一数据集且类型可配对。")
        return outcome

    # No x: a grouped value column becomes bars; a lone value column a histogram.
    for y_axis in ys:
        group_axis = _group_for(groups, y_axis.dataset.id)
        if group_axis is not None:
            chart = _group_bar_chart(
                y_axis=y_axis,
                group_axis=group_axis,
                title_prefix=title_prefix,
            )
            if chart.point_count:
                outcome.charts.append(chart)
            else:
                outcome.limitations.append(
                    f"「{y_axis.label}」按「{group_axis.label}」分组后没有可用的数值，未生成图表。"
                )
        else:
            chart = _histogram_chart(
                y_axis=y_axis, title_prefix=title_prefix
            )
            if chart is not None:
                outcome.charts.append(chart)
            else:
                outcome.limitations.append(
                    f"「{y_axis.label}」没有可用的数值，未生成分布图。"
                )
    return outcome


# --- resolved axes -----------------------------------------------------------


def _resolve(
    tables: Sequence[DatasetTable],
    mappings: Sequence[VariableMapping],
    outcome: ChartOutcome,
) -> list[_Axis]:
    by_id = {table.dataset.id: table for table in tables}
    axes: list[_Axis] = []
    for mapping in mappings:
        table = by_id.get(mapping.dataset_id)
        if table is None:
            outcome.warnings.append(
                f"映射「{mapping.column_name}」指向的数据集不在本次分析范围内，未绘制。"
            )
            continue
        column = find_column(table.dataset, mapping.column_name)
        if column is None:
            outcome.warnings.append(
                f"数据集中找不到列「{mapping.column_name}」，未绘制该变量。"
            )
            continue
        axes.append(_Axis(role=mapping.role, mapping=mapping, table=table, column=column))
    return axes


def _group_for(groups: Sequence[_Axis], dataset_id: str) -> _Axis | None:
    return next((axis for axis in groups if axis.dataset.id == dataset_id), None)


# --- paired charts -----------------------------------------------------------


def _paired_chart(
    *,
    x_axis: _Axis,
    y_axis: _Axis,
    group_axis: _Axis | None,
    title_prefix: str | None,
    goal: str | None,
    fit_range: dict[str, Any] | None,
    outcome: ChartOutcome,
) -> ChartSpec | None:
    x_type, y_type = x_axis.data_type, y_axis.data_type
    if y_type not in NUMERIC_TYPES:
        outcome.limitations.append(
            f"「{y_axis.label}」不是数值列（{y_type}），无法绘制以数值为纵轴的图表；"
            "请把数值列映射为 y，或先核对列类型。"
        )
        outcome.plan.setdefault("unsupported", []).append(
            f"{y_axis.label} 不是数值列"
        )
        return None

    if x_type in NUMERIC_TYPES:
        chart_type = SCATTER
    elif x_type == "datetime":
        chart_type = LINE
    elif x_type in ("category", "text"):
        chart_type = GROUPED_BAR if group_axis is not None else BAR
    else:
        outcome.limitations.append(
            f"「{x_axis.label}」的列类型为 {x_type}，无法判断适用的基础图表；"
            "请确认该列是数值、时间还是分类。"
        )
        outcome.plan.setdefault("unsupported", []).append(
            f"{x_axis.label} 的列类型不支持配对图"
        )
        return None

    extraction = _extract_pairs(x_axis, y_axis, group_axis, chart_type=chart_type)
    if not extraction["series"]:
        outcome.limitations.append(
            f"「{x_axis.label}」与「{y_axis.label}」之间没有可用的成对观测点，未生成图表。"
        )
        outcome.plan.setdefault("unsupported", []).append(
            "所选变量没有可配对的观测点"
        )
        return None

    total = sum(len(series["points"]) for series in extraction["series"])
    source_block = _sources([x_axis, y_axis, group_axis])
    axes = _axis_payload(x_axis, y_axis)
    filters = _filters(x_axis, y_axis, group_axis, extraction, fit_range=fit_range)
    notes = _notes(x_axis, y_axis, group_axis, extraction, chart_type, fit_range)
    title = _paired_title(x_axis, y_axis, group_axis, extraction, title_prefix)
    unit = y_axis.unit
    data_ref = x_axis.dataset.data_ref
    description = _description(
        chart_type=chart_type,
        x_axis=x_axis,
        y_axis=y_axis,
        point_count=total,
        dataset=_dataset_name(x_axis, extraction),
        extraction=extraction,
        goal=goal,
    )
    return _chart(
        chart_type=chart_type,
        title=title,
        x_axis=axes["x"],
        y_axis=axes["y"],
        series=extraction["series"],
        unit=unit,
        data_ref=data_ref,
        description=description,
        data_range=extraction["range"],
        filters=filters,
        missing_handling=extraction["missing"],
        point_count=total,
        sources=source_block,
        notes=notes,
    )


def _paired_title(
    x_axis: _Axis,
    y_axis: _Axis,
    group_axis: _Axis | None,
    extraction: dict[str, Any],
    prefix: str | None,
) -> str:
    x_text = _with_unit(x_axis.label, x_axis.unit)
    y_text = _with_unit(y_axis.label, y_axis.unit)
    names = extraction["dataset_names"]
    head = f"{y_text} – {x_text}"
    if group_axis is not None:
        head += f"（按 {group_axis.label} 分组）"
    body = f"{head}：原始观测（{names}，n={extraction['point_count']}）"
    return f"{prefix} · {body}" if prefix else body


def _description(
    *,
    chart_type: str,
    x_axis: _Axis,
    y_axis: _Axis,
    point_count: int,
    dataset: str,
    extraction: dict[str, Any],
    goal: str | None = None,
) -> str:
    kind = {
        SCATTER: "散点图（不连线，避免暗示观测顺序）",
        LINE: "折线图（按时间升序连接）",
        BAR: "柱状图（分类均值）",
        GROUPED_BAR: "分组柱状图（按组别保留身份）",
    }.get(chart_type, chart_type)
    purpose = "，这些点可作为拟合的原始观测" if goal == "fit" else ""
    return (
        f"{kind}：纵轴 {y_axis.label}（{y_axis.unit or '单位未记录'}），"
        f"横轴 {x_axis.label}（{x_axis.unit or '单位未记录'}）；"
        f"数据来自 {dataset}，使用全部 {point_count} 个有效观测点{purpose}。"
        f"{' 分级均值见 series.statistics。' if chart_type in (BAR, GROUPED_BAR) else ''}"
    )


def _extract_pairs(
    x_axis: _Axis,
    y_axis: _Axis,
    group_axis: _Axis | None,
    *,
    chart_type: str,
) -> dict[str, Any]:
    """Full-table pairing with per-reason exclusion counts.

    A category x is aggregated to means for a bar; a numeric/time x keeps each
    observation. The file is read once, all rows, never ``preview_rows``.
    """

    series: dict[tuple[str, str], dict[str, Any]] = {}
    missing = {
        "policy": MISSING_POLICY,
        "rows_read": 0,
        "excluded_rows": 0,
        "x_missing": 0,
        "y_missing": 0,
        "x_non_numeric": 0,
        "y_non_numeric": 0,
        "group_missing": 0,
        "per_column": {},
    }
    missing["per_column"][x_axis.field] = {"missing": 0, "non_numeric": 0}
    if y_axis.field != x_axis.field:
        missing["per_column"][y_axis.field] = {"missing": 0, "non_numeric": 0}
    if group_axis is not None:
        missing["per_column"][group_axis.field] = {"missing": 0, "non_numeric": 0}

    numeric_x = chart_type == SCATTER
    datetime_x = chart_type == LINE
    for row in x_axis.table.rows:
        missing["rows_read"] += 1
        x_raw = _cell(row, x_axis.field)
        y_raw = _cell(row, y_axis.field)
        group_value = _cell(row, group_axis.field) if group_axis is not None else ""

        x_value: Any = None
        if _is_missing(x_raw):
            missing["x_missing"] += 1
            missing["per_column"][x_axis.field]["missing"] += 1
        elif numeric_x:
            x_value = _as_number(x_raw)
            if x_value is None:
                missing["x_non_numeric"] += 1
                missing["per_column"][x_axis.field]["non_numeric"] += 1
        else:
            x_value = x_raw.strip()
        y_value = _as_number(y_raw)
        if _is_missing(y_raw):
            missing["y_missing"] += 1
            missing["per_column"][y_axis.field]["missing"] += 1
            y_value = None
        elif y_value is None:
            missing["y_non_numeric"] += 1
            missing["per_column"][y_axis.field]["non_numeric"] += 1
        if group_axis is not None and _is_missing(group_value):
            missing["group_missing"] += 1
            missing["per_column"][group_axis.field]["missing"] += 1
            group_value = ""

        if x_value is None or y_value is None:
            missing["excluded_rows"] += 1
            continue

        label = group_value.strip() if group_axis is not None else ""
        key = (x_axis.dataset.id, label)
        bucket = series.setdefault(
            key,
            {
                "label": label or _dataset_label(x_axis),
                "kind": "observed",
                "source_type": "dataset",
                "dataset_id": x_axis.dataset.id,
                "dataset_name": x_axis.dataset.name,
                "group": label or None,
                "x_column": x_axis.field,
                "y_column": y_axis.field,
                "x_unit": x_axis.unit,
                "y_unit": y_axis.unit,
                "data_ref": x_axis.dataset.data_ref,
                "observation_type": "raw_observations",
                "points": [],
                "_categories": {},
            },
        )
        bucket["points"].append([x_value, y_value])
        if chart_type in (BAR, GROUPED_BAR):
            bucket["_categories"].setdefault(str(x_value), []).append(float(y_value))

    # A line must connect in time order even when the file rows are shuffled.
    ordered_series: list[dict[str, Any]] = []
    for bucket in series.values():
        bucket["point_count"] = len(bucket["points"])
        if datetime_x:
            bucket["points"] = sorted(bucket["points"], key=lambda point: _time_key(point[0]))
            bucket["time_order"] = "ascending"
        categories = bucket.pop("_categories", None)
        if categories:
            stats = [
                _category_stats(category, values)
                for category, values in categories.items()
            ]
            bucket["categories"] = [item["category"] for item in stats]
            bucket["values"] = [item["mean"] for item in stats]
            bucket["statistics"] = stats
            bucket["n"] = sum(item["n"] for item in stats)
            bucket["value_range"] = [
                min(item["min"] for item in stats),
                max(item["max"] for item in stats),
            ]
        ordered_series.append(bucket)

    ordered_series.sort(key=lambda item: (item["dataset_id"], item["label"]))
    point_count = sum(item["point_count"] for item in ordered_series)
    x_values = [point[0] for item in ordered_series for point in item["points"]]
    y_values = [point[1] for item in ordered_series for point in item["points"]]
    value_range = {
        "x": [_bound(x_values, low=True), _bound(x_values, low=False)],
        "y": [_bound(y_values, low=True), _bound(y_values, low=False)],
        "x_unit": x_axis.unit,
        "y_unit": y_axis.unit,
        "x_type": x_axis.data_type,
        "y_type": y_axis.data_type,
    }
    dataset_names = "、".join(
        dict.fromkeys(item["dataset_name"] for item in ordered_series)
    )
    return {
        "series": ordered_series,
        "point_count": point_count,
        "missing": missing,
        "range": value_range,
        "dataset_names": dataset_names,
        "group_levels": sorted(
            {item["group"] for item in ordered_series if item["group"] is not None}
        ),
    }


def _category_stats(category: str, values: Sequence[float]) -> dict[str, Any]:
    count = len(values)
    mean = sum(values) / count
    sd = None
    if count > 1:
        sd = math.sqrt(sum((value - mean) ** 2 for value in values) / (count - 1))
    return {
        "category": category,
        "n": count,
        "mean": round(mean, 6),
        "sd": None if sd is None else round(sd, 6),
        "min": round(min(values), 6),
        "max": round(max(values), 6),
    }


# --- grouped bar / histogram -------------------------------------------------


def _group_bar_chart(
    *,
    y_axis: _Axis,
    group_axis: _Axis,
    title_prefix: str | None,
) -> ChartSpec:
    values_by_group: dict[str, list[float]] = {}
    missing = {
        "policy": MISSING_POLICY,
        "rows_read": 0,
        "excluded_rows": 0,
        "y_missing": 0,
        "y_non_numeric": 0,
        "group_missing": 0,
        "per_column": {
            y_axis.field: {"missing": 0, "non_numeric": 0},
            group_axis.field: {"missing": 0},
        },
    }
    for row in y_axis.table.rows:
        missing["rows_read"] += 1
        group_value = _cell(row, group_axis.field).strip()
        if _is_missing(group_value):
            missing["group_missing"] += 1
            missing["per_column"][group_axis.field]["missing"] += 1
            missing["excluded_rows"] += 1
            continue
        raw = _cell(row, y_axis.field)
        if _is_missing(raw):
            missing["y_missing"] += 1
            missing["per_column"][y_axis.field]["missing"] += 1
            missing["excluded_rows"] += 1
            continue
        number = _as_number(raw)
        if number is None:
            missing["y_non_numeric"] += 1
            missing["per_column"][y_axis.field]["non_numeric"] += 1
            missing["excluded_rows"] += 1
            continue
        values_by_group.setdefault(group_value, []).append(number)

    statistics = [
        _category_stats(label, values)
        for label, values in sorted(values_by_group.items())
    ]
    if not statistics:
        statistics = []
    total = sum(item["n"] for item in statistics)
    y_label = _with_unit(y_axis.label, y_axis.unit)
    title = f"{title_prefix} · {y_label} 按 {group_axis.label} 分组（原始观测，n={total}）" if title_prefix else (
        f"{y_label} 按 {group_axis.label} 分组（原始观测，n={total}）"
    )
    series = [
        {
            "label": _dataset_label(y_axis),
            "kind": "observed",
            "source_type": "dataset",
            "dataset_id": y_axis.dataset.id,
            "dataset_name": y_axis.dataset.name,
            "x_column": group_axis.field,
            "y_column": y_axis.field,
            "x_unit": None,
            "y_unit": y_axis.unit,
            "data_ref": y_axis.dataset.data_ref,
            "observation_type": "raw_observations",
            "group": None,
            "group_column": group_axis.field,
            "categories": [item["category"] for item in statistics],
            "values": [item["mean"] for item in statistics],
            "statistics": statistics,
            "n": total,
            "point_count": total,
            "value_range": [
                min(item["min"] for item in statistics),
                max(item["max"] for item in statistics),
            ]
            if statistics
            else None,
        }
    ]
    ranges = {
        "x": [item["category"] for item in statistics],
        "y": [
            min(item["min"] for item in statistics),
            max(item["max"] for item in statistics),
        ]
        if statistics
        else [None, None],
        "y_unit": y_axis.unit,
        "x_type": "category",
        "y_type": y_axis.data_type,
    }
    return _chart(
        chart_type=GROUPED_BAR,
        title=title,
        x_axis={
            "name": group_axis.label,
            "label": group_axis.label,
            "field": group_axis.field,
            "column": group_axis.field,
            "unit": None,
            "data_type": group_axis.data_type,
            "role": "group",
        },
        y_axis={
            "name": y_axis.label,
            "label": y_axis.label,
            "field": y_axis.field,
            "column": y_axis.field,
            "unit": y_axis.unit,
            "data_type": y_axis.data_type,
            "role": "value",
        },
        series=series,
        unit=y_axis.unit,
        data_ref=y_axis.dataset.data_ref,
        description=(
            f"分组柱状图：按「{group_axis.label}」比较 {y_label} 的组均值；"
            f"使用全部有效观测 {total} 个，柱高为均值，误差信息见 series.statistics（n、sd）。"
        ),
        data_range=ranges,
        filters=[
            {"kind": "scope", "dataset_ids": [y_axis.dataset.id], "rows": "全量数据行"},
            {
                "kind": "paired_observations",
                "excluded_rows": missing["excluded_rows"],
                "group_missing": missing["group_missing"],
                "value_missing_or_non_numeric": missing["y_missing"]
                + missing["y_non_numeric"],
                "policy": MISSING_POLICY,
            },
        ],
        missing_handling=missing,
        point_count=total,
        sources=_sources([y_axis, group_axis]),
        notes=[
            "柱高为组均值，不使用预览行；每组的样本量与标准差在 series.statistics 中。",
        ],
    )


def _histogram_chart(
    *, y_axis: _Axis, title_prefix: str | None
) -> ChartSpec | None:
    values: list[float] = []
    missing = {
        "policy": MISSING_POLICY,
        "rows_read": 0,
        "excluded_rows": 0,
        "missing": 0,
        "non_numeric": 0,
        "per_column": {y_axis.field: {"missing": 0, "non_numeric": 0}},
    }
    for row in y_axis.table.rows:
        missing["rows_read"] += 1
        raw = _cell(row, y_axis.field)
        if _is_missing(raw):
            missing["missing"] += 1
            missing["excluded_rows"] += 1
            missing["per_column"][y_axis.field]["missing"] += 1
            continue
        number = _as_number(raw)
        if number is None:
            missing["non_numeric"] += 1
            missing["excluded_rows"] += 1
            missing["per_column"][y_axis.field]["non_numeric"] += 1
            continue
        values.append(number)
    if not values:
        return None
    bins = _bins(values)
    y_label = _with_unit(y_axis.label, y_axis.unit)
    title = f"{title_prefix} · {y_label} 分布（原始观测，n={len(values)}）" if title_prefix else (
        f"{y_label} 分布（原始观测，n={len(values)}）"
    )
    return _chart(
        chart_type=HISTOGRAM,
        title=title,
        x_axis={
            "name": y_axis.label,
            "label": y_axis.label,
            "field": y_axis.field,
            "column": y_axis.field,
            "unit": y_axis.unit,
            "data_type": y_axis.data_type,
            "role": "value",
        },
        y_axis={"name": "频数", "label": "频数", "field": None, "unit": "条"},
        series=[
            {
                "label": _dataset_label(y_axis),
                "kind": "observed",
                "source_type": "dataset",
                "dataset_id": y_axis.dataset.id,
                "dataset_name": y_axis.dataset.name,
                "x_column": y_axis.field,
                "y_column": None,
                "x_unit": y_axis.unit,
                "y_unit": None,
                "data_ref": y_axis.dataset.data_ref,
                "observation_type": "raw_observations",
                "group": None,
                "values": values,
                "bins": bins,
                "point_count": len(values),
                "n": len(values),
                "value_range": [min(values), max(values)],
            }
        ],
        unit=y_axis.unit,
        data_ref=y_axis.dataset.data_ref,
        description=(
            f"直方图：{y_label} 的分布，使用全部 {len(values)} 个有效观测值；"
            "分箱区间与频数见 series.bins。"
        ),
        data_range={
            "x": [min(values), max(values)],
            "y": [0, max(item["count"] for item in bins)],
            "x_unit": y_axis.unit,
            "x_type": y_axis.data_type,
        },
        filters=[
            {"kind": "scope", "dataset_ids": [y_axis.dataset.id], "rows": "全量数据行"},
            {
                "kind": "single_column",
                "excluded_rows": missing["excluded_rows"],
                "missing_or_non_numeric": missing["missing"] + missing["non_numeric"],
                "policy": MISSING_POLICY,
            },
        ],
        missing_handling=missing,
        point_count=len(values),
        sources=_sources([y_axis]),
        notes=["未分组；每组比较请把分类列映射为 group 后改用分组柱状图。"],
    )


def _bins(values: Sequence[float]) -> list[dict[str, Any]]:
    count = max(1, min(20, int(round(math.sqrt(len(values))))))
    low, high = min(values), max(values)
    if high == low:
        return [{"lower": low, "upper": high, "count": len(values)}]
    width = (high - low) / count
    edges = [low + width * index for index in range(count + 1)]
    edges[-1] = high
    out = [
        {"lower": round(edges[index], 6), "upper": round(edges[index + 1], 6), "count": 0}
        for index in range(count)
    ]
    for value in values:
        index = min(int((value - low) / width), count - 1)
        out[index]["count"] += 1
    return out


# --- provenance helpers ------------------------------------------------------


def _axis_payload(x_axis: _Axis, y_axis: _Axis) -> dict[str, dict[str, Any]]:
    return {
        "x": {
            "name": x_axis.label,
            "label": x_axis.label,
            "field": x_axis.field,
            "column": x_axis.field,
            "unit": x_axis.unit,
            "data_type": x_axis.data_type,
            "role": x_axis.mapping.role if x_axis.mapping else "x",
        },
        "y": {
            "name": y_axis.label,
            "label": y_axis.label,
            "field": y_axis.field,
            "column": y_axis.field,
            "unit": y_axis.unit,
            "data_type": y_axis.data_type,
            "role": y_axis.mapping.role if y_axis.mapping else "y",
        },
    }


def _filters(
    x_axis: _Axis,
    y_axis: _Axis,
    group_axis: _Axis | None,
    extraction: dict[str, Any],
    *,
    fit_range: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    missing = extraction["missing"]
    filters: list[dict[str, Any]] = [
        {
            "kind": "scope",
            "dataset_ids": [x_axis.dataset.id],
            "rows": "全量数据行（非预览行）",
            "columns": [x_axis.field, y_axis.field]
            + ([group_axis.field] if group_axis is not None else []),
        },
        {
            "kind": "paired_observations",
            "excluded_rows": missing["excluded_rows"],
            "x_missing": missing["x_missing"],
            "y_missing": missing["y_missing"],
            "x_non_numeric": missing["x_non_numeric"],
            "y_non_numeric": missing["y_non_numeric"],
            "group_missing": missing["group_missing"],
            "policy": MISSING_POLICY,
        },
    ]
    if fit_range:
        low, high = fit_range.get("x_min"), fit_range.get("x_max")
        excluded = 0
        if low is not None and high is not None:
            for series in extraction["series"]:
                excluded += sum(
                    1 for point in series["points"] if not (low <= point[0] <= high)
                )
        filters.append(
            {
                "kind": "fit_range",
                "x_min": low,
                "x_max": high,
                "excluded_points": excluded,
                "policy": "拟合只使用范围内的点；范围外观测仍保留在原始数据图表中，不外推。",
            }
        )
    return filters


def _notes(
    x_axis: _Axis,
    y_axis: _Axis,
    group_axis: _Axis | None,
    extraction: dict[str, Any],
    chart_type: str,
    fit_range: dict[str, Any] | None,
) -> list[str]:
    notes: list[str] = []
    if chart_type == SCATTER:
        notes.append("散点不连线：数值 x 的顺序不一定是观测顺序。")
    if chart_type == LINE:
        notes.append("折线按时间升序连接；如果原始行序不同，已按时间重排。")
    if group_axis is not None:
        notes.append(
            "不同组分别作为独立序列，未合并为同一组；组别同时写在 series.group。"
        )
    if not x_axis.unit or not y_axis.unit:
        notes.append("至少一侧未记录单位，坐标轴单位按原表标注为未记录，未做推断。")
    if x_axis.unit and y_axis.unit and x_axis.unit != y_axis.unit:
        notes.append(
            f"x/y 单位不同（{x_axis.unit} 与 {y_axis.unit}），"
            "这是两个变量的原始单位，没有做换算。"
        )
    if extraction["missing"]["excluded_rows"]:
        notes.append(
            f"{extraction['missing']['excluded_rows']} 行因缺失或非数字未参与该图，"
            "详见 filters 与 missing_handling。"
        )
    if fit_range:
        notes.append("拟合范围已单独标注；范围外点不会被静默删除。")
    return notes


def _sources(axes: Iterable[_Axis | None]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for axis in axes:
        if axis is None:
            continue
        key = (axis.dataset.id, axis.field)
        if key in seen:
            continue
        seen.add(key)
        dataset = axis.dataset
        existing = next(
            (item for item in out if item["source_id"] == dataset.id), None
        )
        if existing is None:
            out.append(
                {
                    "source_type": "dataset",
                    "source_id": dataset.id,
                    "dataset_id": dataset.id,
                    "label": dataset.name,
                    "file_name": dataset.file_name,
                    "data_ref": dataset.data_ref,
                    "columns": [axis.field],
                }
            )
        elif axis.field not in existing["columns"]:
            existing["columns"].append(axis.field)
    return out


def _dataset_label(axis: _Axis) -> str:
    return axis.dataset.name


def _dataset_name(axis: _Axis, extraction: dict[str, Any]) -> str:
    return extraction.get("dataset_names") or axis.dataset.name


def _with_unit(label: str, unit: str | None) -> str:
    return f"{label}（{unit}）" if unit else f"{label}（单位未记录）"


def _cell(row: dict[str, Any], field: str) -> str:
    return str(row.get(field, "")).strip()


def _is_missing(text: str) -> bool:
    return text.strip().lower() in MISSING_TOKENS


def _as_number(text: str) -> float | None:
    stripped = str(text).strip().replace(" ", "")
    if not stripped:
        return None
    if _THOUSANDS.match(stripped):
        stripped = stripped.replace(",", "")
    elif "," in stripped:
        return None
    if not _NUMBER.match(stripped):
        return None
    try:
        value = float(stripped)
    except ValueError:  # pragma: no cover - the regex already guards this
        return None
    return value if math.isfinite(value) else None


def _time_key(value: Any) -> tuple[int, Any]:
    text = str(value)
    for parser in (datetime.fromisoformat,):
        try:
            return (0, parser(text))
        except ValueError:
            continue
    return (1, text)


def _bound(values: Sequence[Any], *, low: bool) -> Any:
    if not values:
        return None
    if isinstance(values[0], str):
        # ISO timestamps sort lexically; the range is displayed, not recomputed.
        return min(values) if low else max(values)
    return round(min(values) if low else max(values), 6)


def _chart(**payload: Any) -> ChartSpec:
    """Build a ChartSpec, ignoring keys an older contract did not define."""

    allowed = set(ChartSpec.__dataclass_fields__)
    return ChartSpec(**{key: value for key, value in payload.items() if key in allowed})
