"""任务 5.6 基础图表与拟合摘要：全量数据、单位、范围与来源。

The assertions mirror the acceptance list: a chart is drawn from the whole table
(not the preview), every series names its source, units never share one axis,
missing cells are counted rather than imputed, a blocked/awaiting fit still shows
raw observations but no fit line, and a fit's metrics carry units and its line is
limited to the observed range.
"""

from __future__ import annotations

import json

from labbox.tasks.analysis import AnalysisResult, VariableMapping
from labbox.tasks.charts import (
    BAR,
    GROUPED_BAR,
    HISTOGRAM,
    LINE,
    SCATTER,
    build_observation_charts,
)
from labbox.tasks.datasets import read_csv

from conftest import FIT_MAPPINGS, GROUP_MAPPINGS, TASK_BOX, TaskStack
from test_fit_preflight import _confirmation


def _mapping(
    table,
    role: str,
    column: str,
    *,
    unit: str | None = None,
    standard_name: str | None = None,
) -> VariableMapping:
    return VariableMapping(
        dataset_id=table.dataset.id,
        column_name=column,
        standard_name=standard_name or column,
        dataset_unit=unit,
        role=role,
    )


def _full_table(rows: int = 30, *, bad_cell: bool = False):
    lines = ["浓度(mg/L),吸附量(mg/g)"]
    for index in range(rows):
        value = "" if bad_cell and index == 20 else str(2 * index + 1)
        lines.append(f"{index},{value}")
    return read_csv("\n".join(lines), box_id=TASK_BOX, name="全量数据")


# --- chart selection and provenance -----------------------------------------


def test_scatter_uses_every_row_not_the_preview_and_reports_exclusions():
    table = _full_table(bad_cell=True)
    assert len(table.dataset.preview_rows) == 20  # the preview is short on purpose
    outcome = build_observation_charts(
        [table],
        [
            _mapping(table, "x", "浓度(mg/L)", unit="mg/L"),
            _mapping(table, "y", "吸附量(mg/g)", unit="mg/g"),
        ],
    )
    assert len(outcome.charts) == 1
    chart = outcome.charts[0]
    assert chart.chart_type == SCATTER
    assert chart.point_count == 29
    assert chart.series[0]["point_count"] == 29
    assert chart.series[0]["points"][-1] == [29.0, 59.0]
    assert chart.data_range["x"] == [0.0, 29.0]
    assert chart.data_range["y"] == [1.0, 59.0]
    assert chart.sources[0]["dataset_id"] == table.dataset.id
    assert chart.data_ref == table.dataset.data_ref

    paired = next(item for item in chart.filters if item["kind"] == "paired_observations")
    assert paired["excluded_rows"] == 1
    assert paired["y_missing"] == 1
    assert chart.missing_handling["y_missing"] == 1
    assert "不插补" in chart.missing_handling["policy"]
    assert "29" in chart.description
    json.dumps(chart.to_dict(), ensure_ascii=False)


def test_datetime_axis_becomes_a_line_in_time_order():
    table = read_csv(
        "采样时间,吸附量(mg/g)\n"
        "2026-01-03T08:00:00,3\n"
        "2026-01-01T08:00:00,1\n"
        "2026-01-02T08:00:00,2\n",
        box_id=TASK_BOX,
        name="时间数据",
    )
    outcome = build_observation_charts(
        [table],
        [
            _mapping(table, "x", "采样时间"),
            _mapping(table, "y", "吸附量(mg/g)", unit="mg/g"),
        ],
    )
    chart = outcome.charts[0]
    assert chart.chart_type == LINE
    assert [point[0][:10] for point in chart.series[0]["points"]] == [
        "2026-01-01",
        "2026-01-02",
        "2026-01-03",
    ]
    assert any("时间升序" in note for note in chart.notes)
    assert chart.x_axis["data_type"] == "datetime"


def test_categorical_groups_stay_separate_series():
    table = read_csv(
        "处理,组别,去除率(%)\n"
        "酸处理,甲,10\n"
        "酸处理,乙,20\n"
        "碱处理,甲,30\n"
        "碱处理,乙,40\n",
        box_id=TASK_BOX,
        name="分类数据",
    )
    outcome = build_observation_charts(
        [table],
        [
            _mapping(table, "x", "处理"),
            _mapping(table, "y", "去除率(%)", unit="%"),
            _mapping(table, "group", "组别"),
        ],
    )
    chart = outcome.charts[0]
    assert chart.chart_type == GROUPED_BAR
    assert {series["group"] for series in chart.series} == {"甲", "乙"}
    for series in chart.series:
        assert series["source_type"] == "dataset"
        assert series["dataset_id"] == table.dataset.id
        assert series["statistics"]
    assert chart.point_count == 4
    assert chart.unit == "%"


def test_a_value_only_column_becomes_a_histogram_and_bars_need_a_group():
    table = read_csv(
        "吸附量(mg/g)\n1\n2\n3\n4\n5\n6\n",
        box_id=TASK_BOX,
        name="单列数据",
    )
    outcome = build_observation_charts(
        [table], [_mapping(table, "value", "吸附量(mg/g)", unit="mg/g")]
    )
    chart = outcome.charts[0]
    assert chart.chart_type == HISTOGRAM
    assert sum(bin_["count"] for bin_ in chart.series[0]["bins"]) == 6
    assert chart.point_count == 6

    grouped = read_csv(
        "组别,吸附量(mg/g)\n甲,1\n甲,3\n乙,2\n乙,4\n",
        box_id=TASK_BOX,
        name="分组数据",
    )
    bar = build_observation_charts(
        [grouped],
        [
            _mapping(grouped, "group", "组别"),
            _mapping(grouped, "value", "吸附量(mg/g)", unit="mg/g"),
        ],
    ).charts[0]
    assert bar.chart_type == GROUPED_BAR
    assert bar.series[0]["categories"] == ["乙", "甲"]
    assert bar.point_count == 4


def test_different_units_get_separate_charts_not_one_axis():
    left = read_csv(
        "吸附量(mg/g)\n1\n2\n3\n", box_id=TASK_BOX, name="毫克每克"
    )
    right = read_csv(
        "去除率(%)\n10\n20\n30\n", box_id=TASK_BOX, name="百分比"
    )
    outcome = build_observation_charts(
        [left, right],
        [
            _mapping(left, "value", "吸附量(mg/g)", unit="mg/g"),
            _mapping(right, "value", "去除率(%)", unit="%"),
        ],
    )
    assert len(outcome.charts) == 2
    assert {chart.unit for chart in outcome.charts} == {"mg/g", "%"}
    assert all(len(chart.series) == 1 for chart in outcome.charts)


def test_cross_dataset_pairing_is_refused_with_a_reason():
    left = read_csv("x\n1\n2\n3\n", box_id=TASK_BOX, name="左表")
    right = read_csv("y\n2\n4\n6\n", box_id=TASK_BOX, name="右表")
    outcome = build_observation_charts(
        [left, right],
        [
            _mapping(left, "x", "x"),
            _mapping(right, "y", "y", unit="mg/g"),
        ],
    )
    assert outcome.charts == []
    assert any("行对齐" in warning for warning in outcome.warnings)
    assert outcome.plan.get("unsupported")


def test_a_text_x_with_a_numeric_y_is_a_bar_not_a_fake_scatter():
    table = read_csv(
        "样品,吸附量(mg/g)\nA,1\nB,2\nA,3\n", box_id=TASK_BOX, name="文本分类"
    )
    outcome = build_observation_charts(
        [table],
        [
            _mapping(table, "x", "样品"),
            _mapping(table, "y", "吸附量(mg/g)", unit="mg/g"),
        ],
    )
    assert outcome.charts[0].chart_type == BAR
    assert outcome.charts[0].series[0]["statistics"]


# --- analysis integration ----------------------------------------------------


def test_summary_and_group_comparison_return_renderable_charts(task_stack):
    summary = task_stack.service.run(
        task_stack.request(
            question="统计吸附量",
            dataset_ids=[task_stack.names.dataset],
            variable_mappings=GROUP_MAPPINGS,
        )
    )
    analysis = summary.data["analysis"]
    assert analysis["charts"]
    assert summary.data["charts"]
    chart = analysis["charts"][0]
    assert chart["chart_type"] == GROUPED_BAR
    assert chart["point_count"] == 6
    assert chart["sources"][0]["dataset_id"] == task_stack.names.dataset

    compared = task_stack.service.run(
        task_stack.request(
            question="用我的数据比较对照组的吸附量差异是否显著",
            dataset_ids=[task_stack.names.dataset],
            variable_mappings=GROUP_MAPPINGS,
        )
    )
    charts = compared.data["analysis"]["charts"]
    assert [chart["chart_type"] for chart in charts] == ["grouped_bar", "group_boxplot"]
    box = charts[1]
    assert {series["label"] for series in box["series"]} == {"对照组", "改性组"}
    assert box["point_count"] == 6
    assert all(series["n"] == 3 for series in box["series"])


def test_chart_spec_round_trips_with_new_provenance_fields(task_stack):
    summary = task_stack.service.run(
        task_stack.request(
            question="统计吸附量",
            dataset_ids=[task_stack.names.dataset],
            variable_mappings=GROUP_MAPPINGS,
        )
    )
    raw = summary.data["analysis"]
    restored = AnalysisResult.from_dict(raw)
    assert restored.charts
    assert restored.charts[0].to_dict() == raw["charts"][0]
    assert restored.charts[0].filters
    assert restored.charts[0].sources


# --- fit gate and charts -----------------------------------------------------


def _fit_preflight(task_stack):
    return task_stack.service.run(
        task_stack.request(
            question="用初始浓度和吸附量做线性拟合",
            dataset_ids=[task_stack.names.dataset],
            variable_mappings=FIT_MAPPINGS,
        )
    )


def _confirm(task_stack, result, **overrides):
    confirmation = _confirmation(
        result.data["fit_preflight"],
        analysis_id=result.data["analysis_id"],
        **overrides,
    )
    return task_stack.service.confirm_fit(
        TASK_BOX,
        result.data["analysis_id"],
        confirmation,
        user_id=task_stack.names.user,
    )


def test_awaiting_confirmation_shows_raw_points_but_no_fit_line(task_stack):
    result = _fit_preflight(task_stack)
    assert result.data["fit_state"] == "awaiting_confirmation"
    analysis = result.data["analysis"]
    assert analysis["metrics"] == []
    assert [chart["chart_type"] for chart in analysis["charts"]] == [SCATTER]
    chart = analysis["charts"][0]
    assert chart["point_count"] == 6
    assert all(series["kind"] != "fit" for series in chart["series"])
    fit_filter = next(item for item in chart["filters"] if item["kind"] == "fit_range")
    assert fit_filter["x_min"] == 50.0 and fit_filter["x_max"] == 150.0
    assert result.data["charts"][0]["point_count"] == 6


def test_completed_fit_keeps_raw_chart_and_adds_a_bounded_fit_line(task_stack):
    result = _confirm(task_stack, _fit_preflight(task_stack))
    assert result.error is None
    analysis = result.data["analysis"]
    assert analysis["fit_state"] == "completed"
    types = [chart["chart_type"] for chart in analysis["charts"]]
    assert types == [SCATTER, "scatter_with_fit", "scatter_with_fit"]
    assert analysis["charts"][0]["point_count"] == 6

    metrics = {(item["name"], item["group"]): item for item in analysis["metrics"]}
    assert metrics[("slope", "对照组")]["unit"] == "mg/g/mg/L"
    assert metrics[("intercept", "对照组")]["unit"] == "mg/g"
    assert metrics[("residual_sd", "对照组")]["unit"] == "mg/g"
    assert metrics[("r_squared", "对照组")]["unit"] is None
    assert "普通最小二乘" in analysis["method"]
    assert "组别" in analysis["method"]

    fit_chart = analysis["charts"][1]
    fit_series = next(series for series in fit_chart["series"] if series["kind"] == "fit")
    assert fit_series["equation"] == "y = slope * x + intercept"
    assert fit_series["fit_range"]["x_min"] == 50.0
    assert fit_series["line"][0][0] == 50.0 and fit_series["line"][1][0] == 150.0
    assert all(50.0 <= point[0] <= 150.0 for point in fit_chart["series"][0]["points"])


def test_fit_execution_failure_keeps_the_raw_chart_and_no_parameters(
    task_stack, monkeypatch
):
    preflight = _fit_preflight(task_stack)

    def explode(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr("labbox.tasks.fit.linear_fit", explode)
    failed = _confirm(task_stack, preflight)

    assert failed.status.value == "failed"
    assert failed.error.code == "FIT_EXECUTION_FAILED"
    analysis = failed.data["analysis"]
    assert analysis["metrics"] == []
    assert [chart["chart_type"] for chart in analysis["charts"]] == [SCATTER]
    assert analysis["fit_state"] == "failed"


def test_summary_only_input_is_not_drawn_as_raw_observations(task_stack):
    table = read_csv(
        "拟合参数,数值\n速率常数,0.12\n拟合优度R2,0.996\n平衡吸附量,46.2\n",
        box_id=TASK_BOX,
        name="汇总参数",
    )
    task_stack.datasets.add(table)
    result = task_stack.service.run(
        task_stack.request(
            question="用拟合参数和数值做拟合",
            dataset_ids=[table.dataset.id],
            variable_mappings=[
                {"role": "x", "column_name": "拟合参数"},
                {"role": "y", "column_name": "数值"},
            ],
        )
    )
    assert result.status.value == "failed"
    assert result.data["analysis"]["metrics"] == []
    assert result.data["analysis"]["charts"] == []
    assert any("原始观测点" in note for note in result.data["analysis"]["limitations"])
    assert any("原始观测点" in warning for warning in result.warnings)


def test_time_series_is_drawn_as_a_line_through_the_service(task_stack):
    table = read_csv(
        "采样时间,去除率(%)\n"
        "2026-01-03T08:00:00,62\n"
        "2026-01-01T08:00:00,55\n"
        "2026-01-02T08:00:00,\n"
        "2026-01-04T08:00:00,78\n",
        box_id=TASK_BOX,
        name="时间数据",
    )
    task_stack.datasets.add(table)
    result = task_stack.service.run(
        task_stack.request(
            question="按采样时间查看去除率",
            task_type="data_analysis",
            method="data_summary",
            dataset_ids=[table.dataset.id],
            variable_mappings=[
                {"role": "x", "column_name": "采样时间"},
                {"role": "value", "column_name": "去除率(%)"},
            ],
        )
    )
    assert result.error is None
    chart = result.data["analysis"]["charts"][0]
    assert chart["chart_type"] == LINE
    assert chart["point_count"] == 3
    assert chart["filters"][1]["y_missing"] == 1
    assert result.data["analysis"]["metrics"][0]["name"] == "去除率.n"


def test_blocked_fit_still_offers_the_observed_scatter(task_stack):
    table = read_csv(
        "x,y\n1,2\n2,4\n3,6\n", box_id=TASK_BOX, name="无单位数据"
    )
    task_stack.datasets.add(table)
    result = task_stack.service.run(
        task_stack.request(
            question="拟合 x 和 y",
            dataset_ids=[table.dataset.id],
            variable_mappings=[
                {"role": "x", "column_name": "x"},
                {"role": "y", "column_name": "y"},
            ],
        )
    )
    assert result.status.value == "failed"
    assert result.data["analysis"]["metrics"] == []
    charts = result.data["analysis"]["charts"]
    assert [chart["chart_type"] for chart in charts] == [SCATTER]
    assert all(series["kind"] != "fit" for series in charts[0]["series"])
