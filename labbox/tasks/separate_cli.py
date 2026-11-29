"""Command line demo for task 5.7 — 不可比时分开分析.

    python -m labbox.tasks.separate_cli demo

The demo drives the same ``TaskService.run`` entry point the UI uses and shows
what acceptance is about:

* data from different conditions/sources never becomes one common statistic or
  one common curve;
* every usable group still gets its own statistics/chart with source, variable,
  unit and n;
* observed differences and the information needed before a future merge are
  structured rows, not prose;
* a paper's summary values are a summary group only, and no fit is executed;
* a group with raw x/y observations is handed to task 5.5's preflight, but stays
  ``awaiting_confirmation`` until that separate gate is confirmed.

All papers and CSVs are synthetic fixtures written in this file.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Any

from labbox.boxscope import BoxRegistry
from labbox.experiments import ExperimentStore
from labbox.parsing import PaperStore, parse_pasted_text
from labbox.qa.store import QAStore

from .analysis import AnalysisStore
from .datasets import DatasetStore, read_csv
from .models import TaskRequest
from .service import TaskService

BOX = "box-separate-demo"
OTHER_BOX = "box-separate-other"
USER = "researcher-separate"
OTHER_USER = "researcher-other"

PAPER = """稻壳生物炭对亚甲基蓝的吸附

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度对吸附量的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。
溶液 pH 用 0.1 mol/L 盐酸调至 3。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。
准二级动力学模型拟合优度为 0.996。

3. 讨论
本研究的局限是仅考察单一染料体系。
"""

MAIN_CSV = """组别,温度(℃),pH,初始浓度(mg/L),吸附量(mg/g)
对照组,25,3,50,30.2
对照组,25,3,100,45.1
对照组,25,3,150,59.8
改性组,25,7,50,50.3
改性组,25,7,100,65.4
改性组,25,7,150,79.9
"""

HOT_CSV = """组别,温度(℃),pH,初始浓度(mg/L),吸附量(mg/g)
对照组,35,3,50,31.2
对照组,35,3,100,46.1
对照组,35,3,150,60.8
"""

MG_ML_CSV = """温度(℃),pH,吸附量(mg/mL)
25,3,0.030
25,3,0.045
25,3,0.060
"""

MG_L_CSV = """温度(℃),pH,吸附量(mg/L)
25,3,30.0
25,3,45.0
25,3,60.0
"""

UNGROUPED_CSV = """组别,温度(℃),pH,吸附量(mg/g)
对照组,25,3,30.2
对照组,25,3,45.1
,25,3,50.3
"""

FOREIGN_CSV = """组别,吸附量(mg/g)
甲,1.0
乙,2.0
"""


@dataclass
class Material:
    service: TaskService
    datasets: DatasetStore
    records: QAStore
    paper_id: str
    main_id: str
    hot_id: str
    mg_ml_id: str
    mg_l_id: str
    ungrouped_id: str
    foreign_id: str


def _material() -> Material:
    registry = BoxRegistry()
    registry.create(name="分开分析演示", owner_user_id=USER, box_id=BOX)
    registry.create(name="他盒", owner_user_id=OTHER_USER, box_id=OTHER_BOX)

    papers = PaperStore()
    parsed = parse_pasted_text(PAPER, box_id=BOX)
    if parsed.failed:
        raise SystemExit(f"样例解析失败：{parsed.error.code} {parsed.error.message}")
    papers.add(parsed)

    datasets = DatasetStore()
    main = read_csv(MAIN_CSV, box_id=BOX, name="数据一（25℃）", file_name="main.csv")
    hot = read_csv(HOT_CSV, box_id=BOX, name="数据二（35℃）", file_name="hot.csv")
    mg_ml = read_csv(MG_ML_CSV, box_id=BOX, name="mg/mL 数据", file_name="mg_ml.csv")
    mg_l = read_csv(MG_L_CSV, box_id=BOX, name="mg/L 数据", file_name="mg_l.csv")
    ungrouped = read_csv(
        UNGROUPED_CSV, box_id=BOX, name="缺组标识数据", file_name="ungrouped.csv"
    )
    foreign = read_csv(
        FOREIGN_CSV, box_id=OTHER_BOX, name="他盒数据", file_name="foreign.csv"
    )
    for table in (main, hot, mg_ml, mg_l, ungrouped, foreign):
        datasets.add(table)

    records = QAStore()
    service = TaskService(
        papers=papers,
        datasets=datasets,
        experiments=ExperimentStore(papers=papers),
        analyses=AnalysisStore(),
        records=records,
        registry=registry,
    )
    return Material(
        service=service,
        datasets=datasets,
        records=records,
        paper_id=parsed.paper.id,
        main_id=main.dataset.id,
        hot_id=hot.dataset.id,
        mg_ml_id=mg_ml.dataset.id,
        mg_l_id=mg_l.dataset.id,
        ungrouped_id=ungrouped.dataset.id,
        foreign_id=foreign.dataset.id,
    )


def _request(material: Material, **kwargs: Any) -> TaskRequest:
    kwargs.setdefault("box_id", BOX)
    kwargs.setdefault("user_id", USER)
    kwargs.setdefault("task_type", "data_analysis")
    kwargs.setdefault("method", "separate_analysis")
    return TaskRequest(**kwargs)


def _main_mappings(material: Material, dataset_id: str) -> list[dict[str, Any]]:
    return [
        {
            "dataset_id": dataset_id,
            "role": "y",
            "column_name": "吸附量(mg/g)",
            "review_status": "confirmed",
        },
        {
            "dataset_id": dataset_id,
            "role": "x",
            "column_name": "初始浓度(mg/L)",
            "review_status": "confirmed",
        },
        {"dataset_id": dataset_id, "role": "group", "column_name": "组别"},
    ]


def _short(text: Any, limit: int = 96) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _print_separate(label: str, result: Any) -> bool:
    data = result.data or {}
    groups = data.get("analysis_groups") or []
    reasons = data.get("separation_reasons") or []
    required = data.get("required_information") or []
    print(f"\n[{label}]")
    print(
        f"   processing_status={result.status.value} "
        f"comparability={data.get('comparability_status')} "
        f"error={result.error.code if result.error else None} "
        f"groups={len(groups)} reasons={len(reasons)} required={len(required)}"
    )
    if result.error:
        print(f"   {_short(result.error.message)}")
        return False
    print(
        f"   merged_estimate={data.get('merged_estimate')} "
        f"cross_group_comparison={data.get('cross_group_comparison')} "
        f"fit_executed={data.get('fit_executed')}"
    )
    for group in groups:
        stats = group.get("statistics") or {}
        print(
            f"   - {group.get('label')} [{group.get('source_type')}/{group.get('status')}] "
            f"n={stats.get('n')} unit={stats.get('unit') or (group.get('reported_values') and 'reported')} "
            f"fit={group.get('fit_state')} charts={len(group.get('charts') or [])}"
        )
        for chart in group.get("charts") or []:
            for series in chart.get("series") or []:
                print(
                    f"       图 {chart.get('chart_type')} · {_short(chart.get('title'), 60)} "
                    f"series={series.get('label')} n={series.get('n')} "
                    f"unit={series.get('unit')} source={series.get('source_type')}:"
                    f"{str(series.get('dataset_id') or series.get('paper_id'))[:8]}"
                )
    for reason in reasons[:10]:
        print(
            f"   差异 {reason.get('dimension_label')}·{reason.get('item_label')}"
            f" [{reason.get('status')}] {_short(reason.get('difference'))}"
        )
    if len(reasons) > 10:
        print(f"   …另有 {len(reasons) - 10} 条差异，见 separation_reasons。")
    for item in required[:10]:
        print(
            f"   待补 {item.get('field')} blocks={item.get('blocks')} "
            f"{_short(item.get('prompt'))}"
        )
    if len(required) > 10:
        print(f"   …另有 {len(required) - 10} 条待补信息，见 required_information。")
    for warning in result.warnings[:3]:
        print(f"   warning {_short(warning)}")
    return True


def command_demo(_args: argparse.Namespace) -> int:
    material = _material()
    print("=" * 84)
    print("研盒 LabBox 任务 5.7 不可比时分开分析演示（合成夹具，非真实论文）")
    print("=" * 84)

    mixed = material.service.run(
        _request(
            material,
            question="数据来源和条件不同，请分开分析，不要合并",
            dataset_ids=[material.main_id, material.hot_id],
            paper_ids=[material.paper_id],
            variable_mappings=[
                *_main_mappings(material, material.main_id),
                *_main_mappings(material, material.hot_id),
            ],
        )
    )
    _print_separate("1. 不同数据集/温度/pH：各组独立统计与图表", mixed)

    units = material.service.run(
        _request(
            material,
            question="两组单位不同，先分开分析",
            dataset_ids=[material.mg_ml_id, material.mg_l_id],
            variable_mappings=[
                {"dataset_id": material.mg_ml_id, "role": "y", "column_name": "吸附量(mg/mL)"},
                {"dataset_id": material.mg_l_id, "role": "y", "column_name": "吸附量(mg/L)"},
            ],
        )
    )
    _print_separate("2. mg/mL 与 mg/L：可换算但未确认，不执行换算", units)

    ungrouped = material.service.run(
        _request(
            material,
            question="有行没有组别，请分别分析",
            dataset_ids=[material.ungrouped_id],
            variable_mappings=[
                {
                    "dataset_id": material.ungrouped_id,
                    "role": "y",
                    "column_name": "吸附量(mg/g)",
                },
                {"dataset_id": material.ungrouped_id, "role": "group", "column_name": "组别"},
            ],
        )
    )
    _print_separate("3. 分组标识缺失：单独成组并列出待补信息", ungrouped)

    paper_only = material.service.run(
        _request(
            material,
            question="只有论文，请分开分析",
            paper_ids=[material.paper_id],
        )
    )
    _print_separate("4. 论文只有汇总值：独立摘要，拟合被阻断", paper_only)

    foreign = material.service.run(
        _request(
            material,
            question="用他盒数据做分开分析",
            dataset_ids=[material.foreign_id],
            variable_mappings=[
                {
                    "dataset_id": material.foreign_id,
                    "role": "y",
                    "column_name": "吸附量(mg/g)",
                }
            ],
        )
    )
    _print_separate("5. 跨盒数据：拒绝，不读取", foreign)

    print("\n" + "-" * 84)
    print(f"QARecord：{len(material.records)} 条；演示完成。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-separate", description="任务 5.7 不可比时分开分析的命令行演示"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="运行分组、差异原因、待补信息与拟合门控场景")
    demo.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
