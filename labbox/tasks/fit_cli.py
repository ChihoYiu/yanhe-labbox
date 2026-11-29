"""Command line demo for task 5.5 — 拟合前确认.

    python -m labbox.tasks.fit_cli demo

Every scenario drives the same service entry point the UI uses. The demo shows the
states that matter for acceptance:

* a fit request returns ``awaiting_confirmation`` and **no** metrics;
* ``confirmed: true`` without the preflight fingerprint is rejected;
* a confirmation bound to the fingerprint runs the unchanged statistics code;
* a changing control condition becomes a grouping proposal, never a silent merge;
* a unit conversion is shown with its formula and only applied after confirmation;
* a paper that reports R² or a rate constant cannot be re-fitted (no raw rows);
* changing a data row after the preflight makes the old confirmation stale.

The papers and CSVs here are synthetic fixtures written in this file.
"""

from __future__ import annotations

import argparse
import sys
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

BOX = "box-fit-demo"
OTHER_BOX = "box-fit-other"
USER = "researcher-fit"
OTHER_USER = "researcher-other"

PAPER = """稻壳生物炭对亚甲基蓝的吸附

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度对吸附量的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。
溶液 pH 用 0.1 mol/L 盐酸调至 3。
采用批次实验，重复三次。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。
准二级动力学模型拟合优度为 0.996。

3. 讨论
本研究的局限是仅考察单一染料体系。
"""

DATASET_CSV = """组别,温度(℃),初始浓度(mg/L),吸附量(mg/g)
对照组,25,50,30.2
对照组,25,100,45.1
对照组,25,150,59.8
改性组,25,50,50.3
改性组,25,100,65.4
改性组,25,150,79.9
"""

CLEAN_CSV = """浓度(mg/L),吸附量(mg/g)
1,2
2,4
3,6
4,8
"""

# A table that looks like a dataset but only holds the paper's reported fit
# parameters: no x/y observation pairs exist, so it must never be re-fitted.
SUMMARY_CSV = """拟合参数,数值
速率常数,0.12
拟合优度R2,0.996
平衡吸附量,46.2
"""

MAPPINGS = [
    {"role": "x", "column_name": "初始浓度(mg/L)"},
    {"role": "y", "column_name": "吸附量(mg/g)"},
]
CONFIRMED_MAPPINGS = [
    {**MAPPINGS[0], "review_status": "confirmed"},
    {**MAPPINGS[1], "review_status": "confirmed"},
]
CLEAN_MAPPINGS = [
    {"role": "x", "column_name": "浓度(mg/L)", "review_status": "confirmed"},
    {"role": "y", "column_name": "吸附量(mg/g)", "review_status": "confirmed"},
]


@dataclass
class Material:
    service: TaskService
    datasets: DatasetStore
    records: QAStore
    box_id: str
    paper_id: str
    dataset_id: str
    clean_dataset_id: str
    summary_dataset_id: str


def _material() -> Material:
    registry = BoxRegistry()
    registry.create(name="拟合门控演示", owner_user_id=USER, box_id=BOX)
    registry.create(name="他盒", owner_user_id=OTHER_USER, box_id=OTHER_BOX)

    papers = PaperStore()
    parsed = parse_pasted_text(PAPER, box_id=BOX)
    if parsed.failed:
        raise SystemExit(f"样例解析失败：{parsed.error.code} {parsed.error.message}")
    papers.add(parsed)

    datasets = DatasetStore()
    table = read_csv(DATASET_CSV, box_id=BOX, name="吸附实验数据", file_name="fit.csv")
    clean = read_csv(CLEAN_CSV, box_id=BOX, name="干净标定数据", file_name="clean.csv")
    summary = read_csv(SUMMARY_CSV, box_id=BOX, name="论文汇总参数表", file_name="summary.csv")
    datasets.add(table)
    datasets.add(clean)
    datasets.add(summary)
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
        box_id=BOX,
        paper_id=parsed.paper.id,
        dataset_id=table.dataset.id,
        clean_dataset_id=clean.dataset.id,
        summary_dataset_id=summary.dataset.id,
    )


def _request(material: Material, **kwargs: Any) -> TaskRequest:
    kwargs.setdefault("box_id", BOX)
    kwargs.setdefault("user_id", USER)
    kwargs.setdefault("task_type", "data_analysis")
    kwargs.setdefault("method", "curve_fit")
    return TaskRequest(**kwargs)


def _confirmation(preflight: dict[str, Any], dataset_id: str | None = None) -> dict[str, Any]:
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


def _print_fit(label: str, result: Any) -> bool:
    data = result.data or {}
    preflight = data.get("fit_preflight") or {}
    state = data.get("fit_state") or preflight.get("fit_state")
    print(f"\n[{label}]")
    print(
        f"   processing_status={result.status.value} fit_state={state} "
        f"error={result.error.code if result.error else None}"
    )
    if preflight:
        print(
            f"   mode={preflight.get('fit_mode')} model={preflight.get('model', {}).get('name')} "
            f"comparability={preflight.get('comparability_status')} "
            f"fingerprint={str(preflight.get('snapshot', {}).get('fingerprint'))[:10]}"
        )
        for item in preflight.get("blocking_reasons") or []:
            print(f"   阻断 {item.get('code')}：{_short(item.get('message'))}")
        for item in preflight.get("confirmations_required") or []:
            print(f"   待确认 {item.get('id')}：{_short(item.get('prompt'))}")
        for check in preflight.get("checks") or []:
            if check.get("status") != "match":
                print(
                    f"   检查 {check.get('dimension_label')}·{check.get('item_label')}"
                    f" [{check.get('status')}] {_short(check.get('difference'))}"
                )
    analysis = data.get("analysis") or {}
    metrics = [
        metric
        for metric in analysis.get("metrics") or []
        if metric.get("name") in ("slope", "intercept", "r_squared", "n")
    ]
    if metrics:
        print(
            "   结果 "
            + "；".join(
                f"{metric.get('group') + ' ' if metric.get('group') else ''}"
                f"{metric.get('name')}={metric.get('value')}"
                for metric in metrics
            )
        )
        print(f"   范围 {analysis.get('fit_preflight', {}).get('fit_range')}")
    if data.get("fit_executed") is False:
        print("   未调用拟合代码。")
    for warning in result.warnings[:2]:
        print(f"   warning {_short(warning)}")
    return state in ("completed", "awaiting_confirmation", "blocked", "failed")


def command_demo(_args: argparse.Namespace) -> int:
    material = _material()
    print("=" * 84)
    print("研盒 LabBox 任务 5.5 拟合前确认演示（合成夹具，非真实论文）")
    print("=" * 84)

    base = material.service.run(
        _request(
            material,
            question="用初始浓度和吸附量做线性拟合",
            dataset_ids=[material.dataset_id],
            variable_mappings=MAPPINGS,
        )
    )
    _print_fit("1. 数据拟合：先预检查，映射/分组待确认", base)
    preflight = base.data["fit_preflight"]
    analysis_id = base.data["analysis_id"]

    paper_only = material.service.run(
        _request(
            material,
            question="用论文里报告的拟合参数重新拟合",
            dataset_ids=[material.summary_dataset_id],
            paper_ids=[material.paper_id],
            variable_mappings=[
                {"role": "x", "column_name": "拟合参数"},
                {"role": "y", "column_name": "数值"},
            ],
        )
    )
    _print_fit("2. 只有论文汇总/拟合参数：阻断，不能重新拟合", paper_only)

    bare = material.service.confirm_fit(
        BOX, analysis_id, {"confirmed": True}, user_id=USER
    )
    print("\n[3. 只传 confirmed=true]")
    print(f"   processing_status={bare.status.value} error={bare.error.code if bare.error else None}")
    print("   指纹缺失，服务端拒绝。")

    confirmed = material.service.confirm_fit(
        BOX, analysis_id, _confirmation(preflight), user_id=USER
    )
    _print_fit("4. 用户确认指纹、映射与分组后执行", confirmed)

    conversion = material.service.run(
        _request(
            material,
            question="把初始浓度换算成 g/L 后做线性拟合",
            dataset_ids=[material.dataset_id],
            variable_mappings=MAPPINGS,
            fit_options={"target_units": {"x": "g/L"}},
        )
    )
    _print_fit("5. 单位换算：先给公式，确认后才执行", conversion)
    if conversion.data.get("fit_preflight"):
        conv_confirmed = material.service.confirm_fit(
            BOX,
            conversion.data["analysis_id"],
            _confirmation(conversion.data["fit_preflight"]),
            user_id=USER,
        )
        _print_fit("6. 换算确认后执行", conv_confirmed)

    clean = material.service.run(
        _request(
            material,
            question="干净数据直接做线性拟合",
            dataset_ids=[material.clean_dataset_id],
            variable_mappings=CLEAN_MAPPINGS,
        )
    )
    _print_fit("7. 无待确认项：预检查通过后自动执行", clean)

    stale_request = material.service.run(
        _request(
            material,
            question="用初始浓度和吸附量做线性拟合",
            dataset_ids=[material.dataset_id],
            variable_mappings=MAPPINGS,
        )
    )
    stale_preflight = stale_request.data["fit_preflight"]
    stale_confirmation = _confirmation(stale_preflight)
    stale_analysis_id = stale_request.data["analysis_id"]
    material.datasets.get(material.dataset_id, BOX).rows[0]["吸附量(mg/g)"] = "99.9"
    stale = material.service.confirm_fit(
        BOX, stale_analysis_id, stale_confirmation, user_id=USER
    )
    print("\n[8. 数据变化后旧确认失效]")
    print(
        f"   processing_status={stale.status.value} "
        f"error={stale.error.code if stale.error else None}"
    )
    print(f"   新的预检查 analysis_id={(stale.data or {}).get('analysis_id')}")

    print("\n" + "-" * 84)
    print(f"QARecord：{len(material.records)} 条；演示完成。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-fit", description="任务 5.5 拟合前确认的命令行演示"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="运行预检查、阻断、确认、换算与失效场景")
    demo.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
