"""Command line demo for task 4.5: 任务模式与路由.

    python -m labbox.tasks.cli demo

`demo` runs eleven requests through one `TaskService`: the five task types (one of
them twice, for the two data-analysis methods), one mixed request that splits into
an ordered plan, two under-specified requests that must come back with a form, and
three isolation refusals. Every request goes through the same entry point the UI
will call, and each scenario prints the routed task type, the status, the citations
the gate kept, and the structured payload keys — so a reviewer can see the routing
rule and the evidence, not just a sentence of prose.

The two papers are the repository's own synthetic fixtures (a parsed PDF and a
pasted manuscript, both stated as 合成夹具, not real papers), the second manuscript
is written here in the same shape so the two are comparable, and the CSV is
generated in `_demo_material`. Nothing is downloaded.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from labbox.boxscope import BoxRegistry
from labbox.experiments import ExperimentStore
from labbox.parsing import PaperStore, parse_pasted_text, parse_pdf_file
from labbox.qa.store import QAStore

from .analysis import AnalysisStore
from .datasets import DatasetStore, read_csv
from .models import TaskRequest, TaskResult
from .service import TaskService

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"

USER = "researcher-1"
BOX = "box-task-demo"
OTHER_BOX = "box-task-other"
OTHER_USER = "researcher-2"

# Second in-box paper. Same shape as samples/synthetic_experiment_zh.txt on purpose:
# task 3.6's rules produce one record with conditions and results, so the comparison
# demo compares two real extractions instead of a hand-built card.
PB_PAPER = """铁改性稻壳生物炭对铅离子的吸附性能

摘要：本文以铁改性稻壳生物炭为吸附剂，考察投加量与初始浓度对铅离子去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g/L，溶液体积 0.1 L，转速 180 rpm，温度 25 摄氏度，反应时间 90 分钟。
溶液 pH 用 0.1 mol/L 氢氧化钠调至 5.0。

2. 结果
平衡吸附量为 58.4 mg/g，去除率为 95.1%。
准二级动力学模型拟合优度为 0.996。

3. 讨论
本研究的局限是仅考察单一吸附体系，未考察共存离子的影响。

4. 结论
改性处理提高了稻壳生物炭对 Pb(II) 的吸附容量。
"""

OTHER_PAPER = """Study of period gene expression in Drosophila melanogaster

Abstract
We measured period length in fruit flies under different light cycles.

1 Introduction
Circadian rhythms in Drosophila are controlled by the period gene.

2 Methods
Flies were reared at 18 degrees and 25 degrees Recorded automatically.

3 Results
The period length shortened by 0.4 hours at the higher temperature.
"""

DATASET_CSV = """组别,温度(℃),初始浓度(mg/L),吸附量(mg/g)
对照组,25,50,30.2
对照组,25,100,45.1
对照组,25,150,59.8
改性组,25,50,50.3
改性组,25,100,65.4
改性组,25,150,79.9
"""

FOREIGN_CSV = """组别,读数
甲,1.0
乙,2.0
"""

GROUP_MAPPINGS = [
    {"role": "group", "column_name": "组别"},
    {"role": "value", "column_name": "吸附量(mg/g)"},
]
FIT_MAPPINGS = [
    {"role": "x", "column_name": "初始浓度(mg/L)"},
    {"role": "y", "column_name": "吸附量(mg/g)"},
]


@dataclass
class Material:
    service: TaskService
    papers: PaperStore
    datasets: DatasetStore
    records: QAStore
    literature_id: str
    modified_id: str
    foreign_paper_id: str
    dataset_id: str
    foreign_dataset_id: str


def _demo_material() -> Material:
    registry = BoxRegistry()
    registry.create(name="生物炭吸附课题", owner_user_id=USER, box_id=BOX)
    registry.create(name="果蝇行为课题", owner_user_id=OTHER_USER, box_id=OTHER_BOX)

    papers = PaperStore()
    literature = parse_pasted_text(
        (SAMPLES / "synthetic_experiment_zh.txt").read_text(encoding="utf-8"),
        box_id=BOX,
    )
    modified = parse_pasted_text(PB_PAPER, box_id=BOX)
    foreign = parse_pasted_text(OTHER_PAPER, box_id=OTHER_BOX)
    # A real parse path as well, so the demo is not only pasted text.
    pdf = parse_pdf_file(SAMPLES / "synthetic_experiment_paper.pdf", box_id=BOX)
    for parsed in (literature, modified, foreign, pdf):
        if parsed.failed:
            raise SystemExit(f"样例解析失败：{parsed.error.code} {parsed.error.message}")
        papers.add(parsed)

    datasets = DatasetStore()
    table = read_csv(
        DATASET_CSV, box_id=BOX, name="吸附实验数据", file_name="adsorption_runs.csv"
    )
    datasets.add(table)
    other_table = read_csv(
        FOREIGN_CSV, box_id=OTHER_BOX, name="他盒数据", file_name="other_box.csv"
    )
    datasets.add(other_table)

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
        papers=papers,
        datasets=datasets,
        records=records,
        literature_id=literature.paper.id,
        modified_id=modified.paper.id,
        foreign_paper_id=foreign.paper.id,
        dataset_id=table.dataset.id,
        foreign_dataset_id=other_table.dataset.id,
    )


# --- output ----------------------------------------------------------------


def _short(text: str, limit: int = 120) -> str:
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _print_result(result: TaskResult) -> None:
    head = (
        f"   status={result.status.value} task_type={result.task_type} "
        f"answer_type={result.answer_type} citations={len(result.citations)} "
        f"claims={len(result.claims)}"
    )
    print(head)
    route = result.route or {}
    if route:
        print(
            f"   路由 rule={route.get('rule')} confidence={route.get('confidence')} "
            f"terms={route.get('matched_terms')}"
        )
    if result.error:
        print(f"   error {result.error.code}：{result.error.message}")
    for item in result.needs_input:
        suffix = f"（{len(item.options)} 个候选）" if item.options else ""
        print(f"   needs_input {item.field}：{_short(item.prompt, 90)}{suffix}")
    for index, step in enumerate(result.sub_results, start=1):
        print(
            f"   子任务 {index} {step.task_type} status={step.status.value} "
            f"citations={len(step.citations)} qa_id={str(step.qa_id or '')[:8]}"
        )
        if step.error:
            print(f"      error {step.error.code}：{step.error.message}")
        for item in step.needs_input:
            print(f"      needs_input {item.field}：{_short(item.prompt, 80)}")
    comparison = (result.data or {}).get("comparison")
    if comparison:
        rows = comparison.get("comparison_dimensions") or []
        counts: dict[str, int] = {}
        for row in rows:
            counts[row.get("comparability")] = counts.get(row.get("comparability"), 0) + 1
        print(
            f"   比较维度 {len(rows)} 行（{counts}）"
            f" conclusion_allowed={comparison.get('conclusion_allowed')}"
        )
        for row in rows[:6]:
            cells = "；".join(
                f"{str(value.get('paper_id'))[:6]}={value.get('raw_value')}"
                f"{(' ' + value['unit']) if value.get('unit') and value['unit'] not in str(value.get('raw_value')) else ''}"
                for value in row.get("values") or []
            )
            print(f"     {row.get('kind')}/{row.get('name')} [{row.get('comparability')}] {cells}")
    analysis = (result.data or {}).get("analysis")
    if analysis:
        print(
            f"   分析 {analysis.get('analysis_type')} method={analysis.get('method')} "
            f"summary={_short(analysis.get('summary') or '', 100)}"
        )
    for text in result.warnings[:3]:
        print(f"   warning {_short(text, 110)}")
    if len(result.warnings) > 3:
        print(f"   warning …共 {len(result.warnings)} 条")
    if result.answer:
        lines = result.answer.splitlines()
        for line in lines[:8]:
            print(f"   | {line}")
        if len(lines) > 8:
            print(f"   | …（共 {len(lines)} 行，完整内容见 to_payload()）")


# --- scenarios -------------------------------------------------------------


@dataclass
class Scenario:
    label: str
    request: TaskRequest
    check: Callable[[TaskResult], bool]
    expect: str = ""


def _scenarios(material: Material) -> list[Scenario]:
    return [
        Scenario(
            "1. 论文总结（UI 明确选中任务类型）",
            TaskRequest(
                box_id=BOX,
                question="总结这篇论文的研究问题、方法、主要发现和局限",
                task_type="paper_summary",
                paper_ids=[material.literature_id],
                user_id=USER,
            ),
            lambda r: r.status.value == "completed" and r.data["summaries"],
            "研究问题/方法/主要发现/局限，每条带引用",
        ),
        Scenario(
            "2. 实验条件提取（UI 明确选中）",
            TaskRequest(
                box_id=BOX,
                question="提取这篇论文的实验条件",
                task_type="experiment_extraction",
                paper_ids=[material.modified_id],
                user_id=USER,
            ),
            lambda r: r.status.value in ("completed", "partial")
            and r.data["experiment_info_ids"],
            "ExperimentInfo 结构化字段 + 字段级出处",
        ),
        Scenario(
            "3. 跨论文比较（自然语言 → paper_comparison）",
            TaskRequest(
                box_id=BOX,
                question="比较两篇论文的实验条件",
                paper_ids=[material.literature_id, material.modified_id],
                user_id=USER,
            ),
            lambda r: r.status.value in ("partial", "completed")
            and r.data["comparison_dimensions"]
            and all(
                "evidence_ids" in value
                for row in r.data["comparison_dimensions"]
                for value in row["values"]
            ),
            "维度、单位、各论文值与出处；条件/单位差异单独列出",
        ),
        Scenario(
            "4. 数据分析·分组比较（自然语言 + 变量映射）",
            TaskRequest(
                box_id=BOX,
                question="用我的数据比较对照组和改性组的吸附量，差异是否显著",
                dataset_ids=[material.dataset_id],
                variable_mappings=GROUP_MAPPINGS,
                user_id=USER,
            ),
            lambda r: r.status.value in ("completed", "partial")
            and r.data["analysis"]["analysis_type"] == "group_comparison",
            "现有统计代码执行，结果持久化为 AnalysisResult",
        ),
        Scenario(
            "5. 数据分析·线性拟合（先预检查，等待确认）",
            TaskRequest(
                box_id=BOX,
                question="用初始浓度和吸附量做线性拟合",
                dataset_ids=[material.dataset_id],
                variable_mappings=FIT_MAPPINGS,
                user_id=USER,
            ),
            lambda r: r.data["fit_state"] == "awaiting_confirmation"
            and r.data["fit_executed"] is False
            and r.data["analysis"]["metrics"] == [],
            "返回映射/分组确认清单；确认前不调用拟合代码（完整流程见 labbox-fit demo）",
        ),
        Scenario(
            "6. 课题盒子问答（自然语言 → box_qa）",
            TaskRequest(
                box_id=BOX,
                question="去除率、平衡吸附量？",
                user_id=USER,
            ),
            lambda r: r.status.value in ("completed", "partial")
            and bool(r.citations)
            and bool(r.claims),
            "复用 4.3 的带证据问答与引用校验",
        ),
        Scenario(
            "7. 混合任务（有序子任务计划）",
            TaskRequest(
                box_id=BOX,
                question="总结这两篇论文的主要发现，然后比较这两篇论文的实验条件",
                paper_ids=[material.literature_id, material.modified_id],
                user_id=USER,
            ),
            lambda r: len(r.sub_results) == 2
            and [step.task_type for step in r.sub_results]
            == ["paper_summary", "paper_comparison"]
            and all(step.qa_id for step in r.sub_results),
            "每个子任务保留自己的输入、结果和引用",
        ),
        Scenario(
            "8. 缺少变量映射 → 请求补充信息",
            TaskRequest(
                box_id=BOX,
                question="用我的数据做个统计分析",
                user_id=USER,
            ),
            lambda r: r.status.value == "failed"
            and r.error is not None
            and r.error.code == "TASK_INPUT_REQUIRED"
            and any(item.field.startswith("variable_mappings") for item in r.needs_input),
            "failed + needs_input，列出候选列",
        ),
        Scenario(
            "9. 未指名论文 → 请求补充信息",
            TaskRequest(box_id=BOX, question="帮我总结一下", user_id=USER),
            lambda r: r.status.value == "failed"
            and any(item.field == "paper_ids" for item in r.needs_input),
            "failed + needs_input，不猜测要总结哪篇",
        ),
        Scenario(
            "10. 跨盒论文 → 隔离拒绝",
            TaskRequest(
                box_id=BOX,
                question="总结这篇论文",
                task_type="paper_summary",
                paper_ids=[material.foreign_paper_id],
                user_id=USER,
            ),
            lambda r: r.status.value == "failed"
            and r.error is not None
            and r.error.code == "TASK_PAPER_NOT_IN_BOX",
            "另一个盒子的论文 ID 不能用来执行任务",
        ),
        Scenario(
            "11. 跨盒数据集 → 隔离拒绝",
            TaskRequest(
                box_id=BOX,
                question="用我的数据做分组比较",
                dataset_ids=[material.foreign_dataset_id],
                variable_mappings=GROUP_MAPPINGS,
                user_id=USER,
            ),
            lambda r: r.status.value == "failed"
            and r.error is not None
            and r.error.code == "TASK_DATASET_NOT_IN_BOX",
            "数据集归属校验发生在任何读取之前",
        ),
        Scenario(
            "12. 无权限盒子 → 隔离拒绝",
            TaskRequest(
                box_id=OTHER_BOX,
                question="总结这篇论文",
                task_type="paper_summary",
                user_id=USER,
            ),
            lambda r: r.status.value == "failed"
            and r.error is not None
            and r.error.code == "BOX_ACCESS_DENIED",
            "不是成员时不暴露盒子是否存在",
        ),
    ]


def command_demo(args: argparse.Namespace) -> int:
    material = _demo_material()
    failures = 0
    print("=" * 78)
    print("研盒 LabBox 任务 4.5 任务模式与路由演示（样例为脚本合成夹具，非真实论文）")
    print("=" * 78)
    for scenario in _scenarios(material):
        result = material.service.run(scenario.request)
        try:
            ok = bool(scenario.check(result))
        except (AttributeError, KeyError, TypeError):
            ok = False
        failures += 0 if ok else 1
        print(f"\n[{'PASS' if ok else 'FAIL'}] {scenario.label}")
        if scenario.expect:
            print(f"   期望：{scenario.expect}")
        _print_result(result)

    print("\n" + "-" * 78)
    print(
        f"记录：{len(material.records)} 条 QARecord（每条任务结果可重新打开），"
        f"数据集 {len(material.datasets)} 份，论文 {len(material.papers.papers(BOX))} 篇在盒内"
    )
    print(f"场景：{len(_scenarios(material))} 个，失败 {failures} 个")
    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-tasks",
        description="任务 4.5 任务模式与路由的命令行演示",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="运行五类任务、混合计划、补充信息与隔离拒绝的演示")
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
