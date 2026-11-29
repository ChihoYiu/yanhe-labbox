"""Shared fixtures: synthetic PDFs generated in-process, never real papers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tools"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import make_samples  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_paper_pdf() -> bytes:
    return make_samples.synthetic_paper_pdf()


@pytest.fixture(scope="session")
def scanned_pdf() -> bytes:
    return make_samples.scanned_like_pdf()


@pytest.fixture(scope="session")
def encrypted_pdf() -> bytes:
    return make_samples.encrypted_pdf()


@pytest.fixture(scope="session")
def meta_rich_pdf() -> bytes:
    """Front matter with every field printed: the `completed` case."""

    return make_samples.meta_rich_pdf()


@pytest.fixture(scope="session")
def meta_ambiguous_pdf() -> bytes:
    """Two publication years and a byline cut off at a comma: the `needs_review` case."""

    return make_samples.meta_ambiguous_pdf()


@pytest.fixture(scope="session")
def not_a_pdf() -> bytes:
    return make_samples.not_a_pdf()


# --- task 4.5 fixtures -------------------------------------------------------

TASK_BOX = "box-task-fixture-0000-0000-0000-000000000001"
TASK_OTHER_BOX = "box-task-fixture-0000-0000-0000-000000000002"
TASK_USER = "researcher-fixture"
TASK_OTHER_USER = "researcher-other"

ZH_PAPER = """生物炭对亚甲基蓝的吸附去除

摘要：本文以稻壳生物炭为吸附剂，考察投加量与初始浓度对亚甲基蓝去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。
溶液 pH 用 0.1 mol/L 盐酸调至 3。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。
拟二级动力学模型拟合优度为 0.999。

3. 讨论
本研究的局限是仅考察单一染料体系，未验证实际纺织废水中的竞争吸附。

4. 结论
稻壳生物炭可作为亚甲基蓝废水的低成本吸附材料。
"""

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

FOREIGN_PAPER = """Study of period gene expression in Drosophila melanogaster

Abstract
We measured period length in fruit flies under different light cycles.

1 Introduction
Circadian rhythms in Drosophila are controlled by the period gene.

2 Methods
Flies were reared at 18 degrees and 25 degrees Recorded automatically.

3 Results
The period length shortened by 0.4 hours at the higher temperature.
"""

TASK_CSV = """组别,温度(℃),初始浓度(mg/L),吸附量(mg/g)
对照组,25,50,30.2
对照组,25,100,45.1
对照组,25,150,59.8
改性组,25,50,50.3
改性组,25,100,65.4
改性组,25,150,79.9
"""

GROUP_MAPPINGS = [
    {"role": "group", "column_name": "组别"},
    {"role": "value", "column_name": "吸附量(mg/g)"},
]
FIT_MAPPINGS = [
    {"role": "x", "column_name": "初始浓度(mg/L)"},
    {"role": "y", "column_name": "吸附量(mg/g)"},
]


class TaskStack:
    """Two in-box papers, one in-box dataset, one foreign pair, one TaskService."""

    def __init__(self) -> None:
        from types import SimpleNamespace

        from labbox.boxscope import BoxRegistry
        from labbox.experiments import ExperimentStore
        from labbox.parsing import PaperStore, parse_pasted_text
        from labbox.qa.store import QAStore
        from labbox.tasks.analysis import AnalysisStore
        from labbox.tasks.datasets import DatasetStore, read_csv
        from labbox.tasks.service import TaskService

        registry = BoxRegistry()
        registry.create(name="夹具盒子", owner_user_id=TASK_USER, box_id=TASK_BOX)
        registry.create(name="他盒", owner_user_id=TASK_OTHER_USER, box_id=TASK_OTHER_BOX)

        papers = PaperStore()
        self.zh = parse_pasted_text(ZH_PAPER, box_id=TASK_BOX)
        self.pb = parse_pasted_text(PB_PAPER, box_id=TASK_BOX)
        self.foreign = parse_pasted_text(FOREIGN_PAPER, box_id=TASK_OTHER_BOX)
        for parsed in (self.zh, self.pb, self.foreign):
            assert not parsed.failed, parsed.error
            papers.add(parsed)

        datasets = DatasetStore()
        self.table = read_csv(TASK_CSV, box_id=TASK_BOX, name="吸附实验数据")
        datasets.add(self.table)
        self.foreign_table = read_csv(
            "组别,读数\n甲,1.0\n乙,2.0\n", box_id=TASK_OTHER_BOX, name="他盒数据"
        )
        datasets.add(self.foreign_table)

        self.papers = papers
        self.datasets = datasets
        self.experiments = ExperimentStore(papers=papers)
        self.analyses = AnalysisStore()
        self.records = QAStore()
        self.registry = registry
        self.service = TaskService(
            papers=papers,
            datasets=datasets,
            experiments=self.experiments,
            analyses=self.analyses,
            records=self.records,
            registry=registry,
        )
        self.names = SimpleNamespace(
            zh=self.zh.paper.id,
            pb=self.pb.paper.id,
            foreign=self.foreign.paper.id,
            dataset=self.table.dataset.id,
            foreign_dataset=self.foreign_table.dataset.id,
            box=TASK_BOX,
            other_box=TASK_OTHER_BOX,
            user=TASK_USER,
            other_user=TASK_OTHER_USER,
        )

    def request(self, **kwargs):
        from labbox.tasks.models import TaskRequest

        kwargs.setdefault("box_id", TASK_BOX)
        kwargs.setdefault("user_id", TASK_USER)
        return TaskRequest(**kwargs)


@pytest.fixture()
def task_stack() -> TaskStack:
    return TaskStack()
