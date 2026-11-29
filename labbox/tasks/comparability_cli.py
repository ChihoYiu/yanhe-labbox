"""Command line demo for task 5.4 — 条件与单位核对.

    python -m labbox.tasks.comparability_cli demo

The papers and CSVs are synthetic fixtures written in this file; no real paper is
downloaded. Each scenario drives :func:`run_comparability_check` through the same
entry point the API uses and prints the per-item verdicts, so a reviewer can see
the difference between:

* all key conditions verified (``comparable``),
* a unit that *could* be converted but was not confirmed (``conversion_required``),
* a condition the paper never reported (``not_reported``),
* a substantive conflict in conditions or units (``not_comparable``).
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import Callable

from labbox.boxscope import BoxRegistry
from labbox.boxscope.context import resolve_box_context
from labbox.experiments import ExperimentStore
from labbox.parsing import PaperStore, parse_pasted_text

from .comparability import run_comparability_check
from .datasets import DatasetStore, read_csv
from .evidence import EvidenceBroker
from .models import TaskRequest, TaskResult

BOX = "box-comparability-demo"
OTHER_BOX = "box-comparability-other"
USER = "researcher-1"
OTHER_USER = "researcher-2"
DEFAULT_CONVERSIONS = [
    {"from_unit": "mg/L", "to_unit": "g/L", "confirmed": True},
]

DATASET_CSV = """组别,温度(℃),pH,接触时间(min),投加量(g),转速(rpm),溶液体积(L),初始浓度(mg/L),吸附量(mg/g)
对照组,25,3,120,0.5,100,0.1,1000,30.2
对照组,25,3,120,0.5,100,0.1,1000,45.1
对照组,25,3,120,0.5,100,0.1,1000,59.8
"""

FOREIGN_CSV = """组别,读数
甲,1.0
乙,2.0
"""

PAPER_MATCH = """稻壳生物炭对亚甲基蓝的吸附

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度对亚甲基蓝去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。
溶液 pH 用 0.1 mol/L 盐酸调至 3。
初始浓度为 1000 mg/L。
采用批次实验，重复三次。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。

3. 讨论
本研究的局限是仅考察单一染料体系。
"""

PAPER_CONVERSION = PAPER_MATCH.replace("初始浓度为 1000 mg/L", "初始浓度为 1 g/L")

PAPER_MISSING_RPM = PAPER_MATCH.replace(
    "，转速 100 rpm", ""
)

PAPER_PH_MISMATCH = PAPER_MATCH.replace("调至 3", "调至 7")

PAPER_WRONG_UNIT = """稻壳生物炭对亚甲基蓝的吸附

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度对亚甲基蓝去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。
溶液 pH 用 0.1 mol/L 盐酸调至 3。
初始浓度为 1000 mg/L。
采用批次实验，重复三次。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。

3. 讨论
本研究的局限是仅考察单一染料体系。
"""

DATA_CONTEXT = {
    "method": "批次实验",
    "sample": {"sample_type": "稻壳生物炭"},
}

MAPPINGS = [
    {
        "role": "x",
        "column_name": "初始浓度(mg/L)",
        "review_status": "confirmed",
        "paper_variable_name": "initial_concentration",
    },
    {
        "role": "value",
        "column_name": "吸附量(mg/g)",
        "review_status": "confirmed",
        "paper_variable_name": "equilibrium_capacity",
    },
]
UNCONFIRMED_MAPPINGS = [
    {**MAPPINGS[0], "review_status": "pending"},
    {**MAPPINGS[1], "review_status": "pending"},
]
WRONG_MAPPINGS = [
    {**MAPPINGS[0], "paper_variable_name": "initial_concentration"},
    {**MAPPINGS[1], "paper_variable_name": "removal_efficiency"},
]


@dataclass
class DemoMaterial:
    papers: PaperStore
    datasets: DatasetStore
    registry: BoxRegistry
    dataset_id: str
    foreign_dataset_id: str
    paper_ids: dict[str, str]
    foreign_paper_id: str
    context: object
    broker: EvidenceBroker


def _material() -> DemoMaterial:
    registry = BoxRegistry()
    registry.create(name="可比性核对演示", owner_user_id=USER, box_id=BOX)
    registry.create(name="他盒", owner_user_id=OTHER_USER, box_id=OTHER_BOX)

    papers = PaperStore()
    texts = {
        "match": PAPER_MATCH,
        "conversion": PAPER_CONVERSION,
        "missing": PAPER_MISSING_RPM,
        "ph": PAPER_PH_MISMATCH,
        "unit": PAPER_WRONG_UNIT,
        "foreign": (
            "A study outside this box\n\n"
            "Abstract\n"
            "We measured a different quantity in a different laboratory.\n\n"
            "2 Methods\n"
            "Samples were measured at 20 degrees.\n"
        ),
    }
    paper_ids: dict[str, str] = {}
    for key, text in texts.items():
        box_id = OTHER_BOX if key == "foreign" else BOX
        parsed = parse_pasted_text(text, box_id=box_id)
        if parsed.failed:
            raise SystemExit(f"样例解析失败：{parsed.error.code} {parsed.error.message}")
        papers.add(parsed)
        paper_ids[key] = parsed.paper.id

    datasets = DatasetStore()
    table = read_csv(DATASET_CSV, box_id=BOX, name="吸附实验数据", file_name="adsorption.csv")
    datasets.add(table)
    foreign = read_csv(FOREIGN_CSV, box_id=OTHER_BOX, name="他盒数据", file_name="other.csv")
    datasets.add(foreign)

    context = resolve_box_context(BOX, user_id=USER, registry=registry)
    return DemoMaterial(
        papers=papers,
        datasets=datasets,
        registry=registry,
        dataset_id=table.dataset.id,
        foreign_dataset_id=foreign.dataset.id,
        paper_ids=paper_ids,
        foreign_paper_id=paper_ids["foreign"],
        context=context,
        broker=EvidenceBroker(context=context, papers=papers, datasets=datasets),
    )


@dataclass
class Scenario:
    label: str
    expect_status: str
    expect_note: str
    request: TaskRequest
    data_context: dict[str, object]
    conversions: list[dict[str, object]]
    check: Callable[[TaskResult], bool]


def _scenarios(material: DemoMaterial) -> list[Scenario]:
    def request(paper_key: str, mappings=MAPPINGS) -> TaskRequest:
        return TaskRequest(
            box_id=BOX,
            question="核对我的数据与论文条件是否可比",
            task_type="data_analysis",
            method="comparability_check",
            dataset_ids=[material.dataset_id],
            paper_ids=[material.paper_ids[paper_key]],
            variable_mappings=mappings,
            user_id=USER,
        )

    return [
        Scenario(
            "1. 条件一致：关键条件、单位与方法均核实",
            "comparable",
            "温度/时间/pH/投加量/转速/体积一致，单位相同",
            request("match"),
            DATA_CONTEXT,
            [],
            lambda result: _status(result) == "comparable",
        ),
        Scenario(
            "2. 单位可换算但未确认：只给公式，不判可比",
            "needs_confirmation",
            "初始浓度 1000 mg/L vs 1 g/L，存在 mg/L → g/L 规则但未执行",
            request("conversion"),
            DATA_CONTEXT,
            [],
            lambda result: _status(result) == "needs_confirmation"
            and _has_check(result, "unit", "conversion_required"),
        ),
        Scenario(
            "3. 单位换算已确认：换算后判一致",
            "comparable",
            "同一场景，用户确认并执行 mg/L → g/L",
            request("conversion"),
            DATA_CONTEXT,
            DEFAULT_CONVERSIONS,
            lambda result: _status(result) == "comparable"
            and _has_check(result, "unit", "match"),
        ),
        Scenario(
            "4. 信息缺失：论文未报告转速",
            "needs_confirmation",
            "数据侧 100 rpm，论文侧未报告；未报告不等于相同",
            request("missing"),
            DATA_CONTEXT,
            [],
            lambda result: _status(result) == "needs_confirmation"
            and any(
                check["dimension"] == "experimental_conditions"
                and check["item"] == "agitation_speed"
                and check["status"] == "not_reported"
                for check in _checks(result)
            ),
        ),
        Scenario(
            "5. 实质不兼容：pH 条件冲突",
            "not_comparable",
            "数据侧 pH=3，论文侧 pH=7",
            request("ph"),
            DATA_CONTEXT,
            [],
            lambda result: _status(result) == "not_comparable"
            and any(
                check["item"] == "ph" and check["status"] == "mismatch"
                for check in _checks(result)
            ),
        ),
        Scenario(
            "6. 测量对象不同：吸附量 vs 去除率",
            "not_comparable",
            "同名映射不成立，mg/g 与 % 也不可换算",
            request("unit", WRONG_MAPPINGS),
            DATA_CONTEXT,
            [],
            lambda result: _status(result) == "not_comparable"
            and any(
                check["dimension"] == "variable_meaning" and check["status"] == "mismatch"
                for check in _checks(result)
            ),
        ),
        Scenario(
            "7. 同名但映射未确认",
            "needs_confirmation",
            "名称相同也仅算待确认，机器不替用户确认",
            request("match", UNCONFIRMED_MAPPINGS),
            DATA_CONTEXT,
            [],
            lambda result: _status(result) == "needs_confirmation"
            and any(
                check["dimension"] == "variable_meaning"
                and check["status"] == "needs_confirmation"
                for check in _checks(result)
            ),
        ),
    ]


def _checks(result: TaskResult) -> list[dict]:
    return list((result.data or {}).get("comparability_checks") or [])


def _status(result: TaskResult) -> str | None:
    return (result.data or {}).get("comparability_status")


def _has_check(result: TaskResult, dimension: str, status: str) -> bool:
    return any(
        check["dimension"] == dimension and check["status"] == status
        for check in _checks(result)
    )


def _short(text: object, limit: int = 96) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _print_result(result: TaskResult) -> None:
    print(
        f"   status={result.status.value} comparability_status={_status(result)} "
        f"checks={len(_checks(result))} citations={len(result.citations)}"
    )
    if result.error:
        print(f"   error {result.error.code}：{result.error.message}")
    for check in _checks(result):
        print(
            f"   [{check['status']}] {check['dimension_label']}·{check['item_label']}："
            f"{check['display']['headline']}"
        )
        if check["status"] != "match":
            print(f"      差异：{_short(check['difference'])}")
            print(f"      影响：{_short(check['impact'])}｜动作：{check['action_label']}")
        conversion = check.get("conversion")
        if conversion:
            print(
                f"      换算：{conversion['formula']}（applied={conversion['applied']}，"
                f"confirmed={conversion['confirmed']}）"
            )
    summary = ((result.data or {}).get("analysis") or {}).get("summary")
    if summary:
        print(f"   摘要：{_short(summary, 180)}")
    for warning in result.warnings[:3]:
        print(f"   warning {_short(warning)}")


def command_demo(_args: argparse.Namespace) -> int:
    material = _material()
    failures = 0
    print("=" * 84)
    print("研盒 LabBox 任务 5.4 条件与单位核对演示（合成夹具，非真实论文）")
    print("=" * 84)
    for scenario in _scenarios(material):
        result = run_comparability_check(
            scenario.request,
            context=material.context,
            broker=material.broker,
            datasets=material.datasets,
            experiments=ExperimentStore(papers=material.papers),
            data_context=scenario.data_context,
            conversions=scenario.conversions,
            persist=False,
        )
        ok = False
        try:
            ok = bool(scenario.check(result))
        except (AttributeError, KeyError, TypeError):
            ok = False
        failures += 0 if ok else 1
        print(f"\n[{'PASS' if ok else 'FAIL'}] {scenario.label}")
        print(f"   期望：{scenario.expect_status}｜{scenario.expect_note}")
        _print_result(result)

    # Isolation: another box's paper or dataset never reaches the check.
    isolation_scenarios = [
        (
            "8. 跨盒论文 → 拒绝",
            TaskRequest(
                box_id=BOX,
                question="核对跨盒论文",
                task_type="data_analysis",
                method="comparability_check",
                dataset_ids=[material.dataset_id],
                paper_ids=[material.foreign_paper_id],
                variable_mappings=MAPPINGS,
                user_id=USER,
            ),
            "TASK_PAPER_NOT_IN_BOX",
        ),
        (
            "9. 跨盒数据集 → 拒绝",
            TaskRequest(
                box_id=BOX,
                question="核对跨盒数据",
                task_type="data_analysis",
                method="comparability_check",
                dataset_ids=[material.foreign_dataset_id],
                paper_ids=[material.paper_ids["match"]],
                variable_mappings=MAPPINGS,
                user_id=USER,
            ),
            "TASK_DATASET_NOT_IN_BOX",
        ),
    ]
    for label, request, code in isolation_scenarios:
        result = run_comparability_check(
            request,
            context=material.context,
            broker=material.broker,
            datasets=material.datasets,
            experiments=ExperimentStore(papers=material.papers),
            data_context=DATA_CONTEXT,
            persist=False,
        )
        ok = result.status.value == "failed" and result.error is not None and result.error.code == code
        failures += 0 if ok else 1
        print(f"\n[{'PASS' if ok else 'FAIL'}] {label}")
        _print_result(result)

    print("\n" + "-" * 84)
    print(f"场景：{len(_scenarios(material)) + len(isolation_scenarios)} 个，失败 {failures} 个")
    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-comparability",
        description="任务 5.4 条件与单位核对的命令行演示",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="运行可比/可换算/缺失/不兼容与隔离场景")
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
