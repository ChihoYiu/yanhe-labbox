"""Command line demo for task 5.6 — 基础图表与拟合摘要.

    python -m labbox.tasks.charts_cli demo

The demo drives the same ``TaskService.run`` entry point the UI uses and prints
the structured chart fields, not a picture:

* summary charts (grouped bars, histogram) with full-row counts, ranges and sources;
* a time series on a datetime x axis, drawn as a line in time order;
* a fit preflight that shows raw observations but no fit line while awaiting
  confirmation;
* the confirmed fit, with slope/intercept units, bounded fit range and one chart
  per group;
* a blocked fit (missing units) that keeps the observed scatter and no parameters;
* a summary-only table that cannot be re-fitted;
* a simulated execution failure that keeps the raw chart and returns the error;
* a cross-dataset pairing that is refused instead of drawn on one axis.

All papers and CSVs are synthetic fixtures written in this file.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any

from labbox.boxscope import BoxRegistry
from labbox.experiments import ExperimentStore
from labbox.parsing import PaperStore
from labbox.qa.store import QAStore

from .analysis import AnalysisStore
from .datasets import DatasetStore, read_csv
from .models import TaskRequest, TaskResult
from .service import TaskService

BOX = "box-charts-demo"
OTHER_BOX = "box-charts-other"
USER = "researcher-charts"

FIT_CSV = """组别,初始浓度(mg/L),吸附量(mg/g)
对照组,50,30.2
对照组,100,45.1
对照组,150,59.8
改性组,50,50.3
改性组,100,65.4
改性组,150,79.9
"""

TIME_CSV = """采样时间,去除率(%)
2026-01-03T08:00:00,62
2026-01-01T08:00:00,55
2026-01-02T08:00:00,
2026-01-04T08:00:00,78
"""

VALUE_CSV = """吸附量(mg/g)
30.2
45.1
59.8
50.3
65.4
79.9
"""

NO_UNIT_CSV = """x,y
1,2
2,4
3,6
"""

SUMMARY_ONLY_CSV = """拟合参数,数值
速率常数,0.12
拟合优度R2,0.996
平衡吸附量,46.2
"""

GROUP_MAPPINGS = [
    {"role": "group", "column_name": "组别"},
    {"role": "value", "column_name": "吸附量(mg/g)"},
]
FIT_MAPPINGS = [
    {"role": "x", "column_name": "初始浓度(mg/L)"},
    {"role": "y", "column_name": "吸附量(mg/g)"},
]
TIME_MAPPINGS = [
    {"role": "x", "column_name": "采样时间"},
    {"role": "value", "column_name": "去除率(%)"},
]
VALUE_MAPPINGS = [{"role": "value", "column_name": "吸附量(mg/g)"}]
NO_UNIT_MAPPINGS = [
    {"role": "x", "column_name": "x"},
    {"role": "y", "column_name": "y"},
]
SUMMARY_MAPPINGS = [
    {"role": "x", "column_name": "拟合参数"},
    {"role": "y", "column_name": "数值"},
]


@dataclass
class Material:
    service: TaskService
    datasets: DatasetStore
    records: QAStore
    ids: dict[str, str]


def _material() -> Material:
    registry = BoxRegistry()
    registry.create(name="图表与拟合演示", owner_user_id=USER, box_id=BOX)
    registry.create(name="他盒", owner_user_id="other", box_id=OTHER_BOX)

    datasets = DatasetStore()
    ids: dict[str, str] = {}
    for name, text in (
        ("拟合数据", FIT_CSV),
        ("时间序列", TIME_CSV),
        ("单列数据", VALUE_CSV),
        ("无单位数据", NO_UNIT_CSV),
        ("汇总参数", SUMMARY_ONLY_CSV),
    ):
        table = read_csv(text, box_id=BOX, name=name)
        datasets.add(table)
        ids[name] = table.dataset.id

    papers = PaperStore()
    records = QAStore()
    service = TaskService(
        papers=papers,
        datasets=datasets,
        experiments=ExperimentStore(papers=papers),
        analyses=AnalysisStore(),
        records=records,
        registry=registry,
    )
    return Material(service=service, datasets=datasets, records=records, ids=ids)


def _request(**kwargs: Any) -> TaskRequest:
    kwargs.setdefault("box_id", BOX)
    kwargs.setdefault("user_id", USER)
    kwargs.setdefault("task_type", "data_analysis")
    return TaskRequest(**kwargs)


def _confirmation(preflight: dict[str, Any]) -> dict[str, Any]:
    variables = preflight.get("variables") or {}
    mappings = [
        {
            key: value.get(key)
            for key in (
                "role",
                "dataset_id",
                "column_name",
                "standard_name",
                "paper_variable_name",
                "paper_unit",
            )
        }
        for value in (variables.get("x"), variables.get("y"))
        if value
    ]
    conversions = [
        {
            key: item.get(key)
            for key in (
                "role",
                "dataset_id",
                "column_name",
                "from_unit",
                "to_unit",
                "formula",
                "rule_id",
            )
        }
        for item in (preflight.get("unit_plan") or {}).get("conversions") or []
    ]
    return {
        "confirmed": True,
        "fingerprint": preflight["snapshot"]["fingerprint"],
        "preflight_id": preflight["preflight_id"],
        "box_id": BOX,
        "user_id": USER,
        "model": preflight["model"]["name"],
        "confirmed_items": [item["id"] for item in preflight["confirmations_required"]],
        "mappings": mappings,
        "conversions": conversions,
        "group_by": (preflight.get("grouping") or {}).get("column_name"),
    }


def _short(text: Any, limit: int = 110) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _print_charts(result: TaskResult, heading: str) -> None:
    data = result.data or {}
    analysis = data.get("analysis") or {}
    print(f"\n[{heading}]")
    print(
        f"   processing_status={result.status.value} "
        f"fit_state={data.get('fit_state') or analysis.get('fit_state')} "
        f"metrics={len(analysis.get('metrics') or [])} "
        f"charts={len(analysis.get('charts') or [])}"
    )
    if result.error:
        print(f"   error {result.error.code}：{result.error.message}")
    for chart in analysis.get("charts") or []:
        print(
            f"   图 {chart['chart_type']}｜{chart['title']}｜"
            f"points={chart.get('point_count')}｜unit={chart.get('unit') or '未记录'}"
        )
        if chart.get("data_range"):
            print(f"      范围 {_short(chart['data_range'], 150)}")
        for item in chart.get("filters") or []:
            print(f"      筛选 {item.get('kind')}：{_short(item, 150)}")
        for series in chart.get("series") or []:
            source = series.get("dataset_id") or series.get("experiment_info_id")
            print(
                f"      序列 {series.get('kind')}｜{_short(series.get('label'), 50)}｜"
                f"来源={str(source)[:8]}｜n={series.get('point_count') or series.get('n')}"
            )
        for note in (chart.get("notes") or [])[:2]:
            print(f"      说明 {_short(note, 130)}")
    for metric in (analysis.get("metrics") or [])[:8]:
        print(
            f"   指标 {metric.get('name')} = {metric.get('value')} "
            f"{metric.get('unit') or '（无单位）'} group={metric.get('group')}"
        )
    for warning in (result.warnings or [])[:3]:
        print(f"   warning {_short(warning, 130)}")


def _chart_types(result: TaskResult) -> list[str]:
    analysis = (result.data or {}).get("analysis") or {}
    return [chart.get("chart_type") for chart in analysis.get("charts") or []]


def _report(label: str, ok: bool, failures: list[str]) -> None:
    print(f"\n[{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        failures.append(label)


def command_demo(_args: argparse.Namespace) -> int:
    material = _material()
    failures: list[str] = []
    print("=" * 88)
    print("研盒 LabBox 任务 5.6 基础图表与拟合摘要演示（合成夹具，非真实论文）")
    print("=" * 88)

    compared = material.service.run(
        _request(
            question="用我的数据比较对照组的吸附量差异是否显著",
            dataset_ids=[material.ids["拟合数据"]],
            variable_mappings=GROUP_MAPPINGS,
        )
    )
    _report(
        "1. 分组比较：分组柱状图 + 箱线图（全量 6 行）",
        _chart_types(compared) == ["grouped_bar", "group_boxplot"]
        and (((compared.data.get("analysis") or {}).get("charts") or [{}])[0]).get(
            "point_count"
        )
        == 6,
        failures,
    )
    _print_charts(compared, "1. 分组比较：分组柱状图 + 箱线图（全量 6 行）")

    time_series = material.service.run(
        _request(
            question="按采样时间查看去除率",
            method="data_summary",
            dataset_ids=[material.ids["时间序列"]],
            variable_mappings=TIME_MAPPINGS,
        )
    )
    _report(
        "2. 时间序列：折线按时间升序，缺失点不插补",
        _chart_types(time_series) == ["line"]
        and (((time_series.data.get("analysis") or {}).get("charts") or [{}])[0]).get(
            "point_count"
        )
        == 3,
        failures,
    )
    _print_charts(time_series, "2. 时间序列：折线按时间升序，缺失点不插补")

    single = material.service.run(
        _request(
            question="查看吸附量分布",
            method="data_summary",
            dataset_ids=[material.ids["单列数据"]],
            variable_mappings=VALUE_MAPPINGS,
        )
    )
    _report(
        "3. 单列数据：直方图（分箱与频数）",
        _chart_types(single) == ["histogram"],
        failures,
    )
    _print_charts(single, "3. 单列数据：直方图（分箱与频数）")

    preflight = material.service.run(
        _request(
            question="用初始浓度和吸附量做线性拟合",
            method="curve_fit",
            dataset_ids=[material.ids["拟合数据"]],
            variable_mappings=FIT_MAPPINGS,
        )
    )
    _report(
        "4. 拟合预检查：有原始观测图，没有拟合线",
        preflight.data.get("fit_state") == "awaiting_confirmation"
        and (preflight.data.get("analysis") or {}).get("metrics") == []
        and _chart_types(preflight) == ["scatter"],
        failures,
    )
    _print_charts(preflight, "4. 拟合预检查：有原始观测图，没有拟合线")

    if preflight.data.get("fit_preflight"):
        confirmed = material.service.confirm_fit(
            BOX,
            preflight.data["analysis_id"],
            _confirmation(preflight.data["fit_preflight"]),
            user_id=USER,
        )
        _report(
            "5. 确认后拟合：范围内拟合线 + 逐组参数与单位",
            confirmed.data.get("fit_state") == "completed"
            and _chart_types(confirmed).count("scatter_with_fit") == 2
            and any(
                metric.get("unit") for metric in confirmed.data["analysis"]["metrics"]
            ),
            failures,
        )
        _print_charts(
            confirmed,
            "5. 确认后拟合：范围内拟合线 + 逐组参数与单位",
        )

    blocked = material.service.run(
        _request(
            question="拟合 x 和 y",
            method="curve_fit",
            dataset_ids=[material.ids["无单位数据"]],
            variable_mappings=NO_UNIT_MAPPINGS,
        )
    )
    _report(
        "6. 无单位：阻断拟合，保留原始散点",
        blocked.error is not None
        and blocked.error.code == "FIT_UNIT_UNKNOWN"
        and _chart_types(blocked) == ["scatter"],
        failures,
    )
    _print_charts(blocked, "6. 无单位：阻断拟合，保留原始散点")

    summary_only = material.service.run(
        _request(
            question="用拟合参数和数值做拟合",
            method="curve_fit",
            dataset_ids=[material.ids["汇总参数"]],
            variable_mappings=SUMMARY_MAPPINGS,
        )
    )
    _report(
        "7. 只有汇总参数：不能当原始观测重新拟合",
        summary_only.error is not None
        and summary_only.error.code == "FIT_SOURCE_IS_SUMMARY"
        and _chart_types(summary_only) == [],
        failures,
    )
    _print_charts(summary_only, "7. 只有汇总参数：不能当原始观测重新拟合")

    failed = _simulate_execution_failure(material)
    _report(
        "8. 模拟执行异常：保留原始图，不返回参数",
        failed.error is not None
        and failed.error.code == "FIT_EXECUTION_FAILED"
        and _chart_types(failed) == ["scatter"]
        and (failed.data.get("analysis") or {}).get("metrics") == [],
        failures,
    )
    _print_charts(failed, "8. 模拟执行异常：保留原始图，不返回参数")

    print("\n[9. 跨数据集配对：拒绝画在同一坐标轴]")
    left = read_csv("x\n1\n2\n3\n", box_id=BOX, name="左表")
    right = read_csv("y\n2\n4\n6\n", box_id=BOX, name="右表")
    outcome = _pair_across_datasets(left, right)
    _report(
        "9. 跨数据集配对：拒绝画在同一坐标轴",
        outcome.charts == [] and bool(outcome.warnings),
        failures,
    )
    for warning in outcome.warnings:
        print(f"   warning {_short(warning, 160)}")
    print(f"   charts={len(outcome.charts)}；请先确认行对齐或分别作图")

    print("\n" + "-" * 88)
    print(
        f"QARecord：{len(material.records)} 条；"
        f"场景：9 个，失败 {len(failures)} 个"
    )
    return 1 if failures else 0


def _simulate_execution_failure(material: Material) -> TaskResult:
    """Drive the real gate, then make the statistics call raise once.

    This is the only way to show the execution-failure branch with valid inputs:
    the preflight correctly guarantees enough points and variation, so a real
    failure requires an injected exception. The raw chart saved by the preflight
    is what the user still sees.
    """

    from . import fit as fit_module

    preflight = material.service.run(
        _request(
            question="用拟合数据再次拟合",
            method="curve_fit",
            dataset_ids=[material.ids["拟合数据"]],
            variable_mappings=FIT_MAPPINGS,
        )
    )
    original = fit_module.linear_fit

    def explode(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("synthetic execution failure")

    fit_module.linear_fit = explode
    try:
        return material.service.confirm_fit(
            BOX,
            preflight.data["analysis_id"],
            _confirmation(preflight.data["fit_preflight"]),
            user_id=USER,
        )
    finally:
        fit_module.linear_fit = original


def _pair_across_datasets(left: Any, right: Any):
    from .analysis import VariableMapping
    from .charts import build_observation_charts

    return build_observation_charts(
        [left, right],
        [
            VariableMapping(
                dataset_id=left.dataset.id,
                column_name="x",
                standard_name="x",
                role="x",
            ),
            VariableMapping(
                dataset_id=right.dataset.id,
                column_name="y",
                standard_name="y",
                dataset_unit="mg/g",
                role="y",
            ),
        ],
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-charts",
        description="任务 5.6 基础图表与拟合摘要的命令行演示",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="运行散点/折线/柱状/直方图与拟合门控场景")
    demo.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
