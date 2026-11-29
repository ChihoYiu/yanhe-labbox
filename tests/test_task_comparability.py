"""任务 5.4 条件与单位核对：逐项结构、状态判定、换算与隔离。

Every test drives the public handler (or ``TaskService``) and checks the
structured rows, because the brief asks for a per-item verdict, not a single
"可比/不可比" sentence.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from labbox.boxscope import BoxRegistry
from labbox.boxscope.context import resolve_box_context
from labbox.experiments import ExperimentStore
from labbox.extraction.extractor import extract_from_store
from labbox.parsing import PaperStore, parse_pasted_text
from labbox.qa.store import QAStore
from labbox.tasks import (
    TASK_DATASET_NOT_IN_BOX,
    TASK_PAPER_NOT_IN_BOX,
    AnalysisResult,
    AnalysisStore,
    DatasetStore,
    TaskRequest,
    TaskService,
    read_csv,
)
from labbox.tasks.comparability import run_comparability_check
from labbox.tasks.evidence import EvidenceBroker
from labbox.tasks.units import conversion_rule, normalize_unit

BOX = "box-cmp-0000-0000-0000-000000000001"
OTHER_BOX = "box-cmp-0000-0000-0000-000000000002"
USER = "researcher-cmp"
OTHER_USER = "researcher-other"

PAPER = """稻壳生物炭对亚甲基蓝的吸附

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

CSV = """组别,温度(℃),pH,接触时间(min),投加量(g),转速(rpm),溶液体积(L),初始浓度(mg/L),吸附量(mg/g)
对照组,25,3,120,0.5,100,0.1,1000,30.2
对照组,25,3,120,0.5,100,0.1,1000,45.1
对照组,25,3,120,0.5,100,0.1,1000,59.8
"""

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
DATA_CONTEXT = {
    "method": "批次实验",
    "sample": {"sample_type": "稻壳生物炭"},
}


@dataclass
class Stack:
    papers: PaperStore
    datasets: DatasetStore
    experiments: ExperimentStore
    analyses: AnalysisStore
    registry: BoxRegistry
    context: object
    broker: EvidenceBroker
    dataset_id: str
    foreign_dataset_id: str
    paper_ids: dict[str, str]
    foreign_paper_id: str

    def request(
        self,
        paper_key: str = "match",
        *,
        mappings=MAPPINGS,
        conversions=(),
        context=None,
        question="核对可比性",
    ) -> TaskRequest:
        return TaskRequest(
            box_id=BOX,
            question=question,
            task_type="data_analysis",
            method="comparability_check",
            dataset_ids=[self.dataset_id],
            paper_ids=[self.paper_ids[paper_key]],
            variable_mappings=[dict(item) for item in mappings],
            data_context=dict(context if context is not None else DATA_CONTEXT),
            unit_conversions=list(conversions),
            user_id=USER,
        )

    def run(self, request: TaskRequest):
        return run_comparability_check(
            request,
            context=self.context,
            broker=self.broker,
            datasets=self.datasets,
            experiments=self.experiments,
            analyses=self.analyses,
            store=self.analyses,
            data_context=request.data_context,
            conversions=request.unit_conversions,
        )


@pytest.fixture()
def stack() -> Stack:
    registry = BoxRegistry()
    registry.create(name="核对盒子", owner_user_id=USER, box_id=BOX)
    registry.create(name="他盒", owner_user_id=OTHER_USER, box_id=OTHER_BOX)

    papers = PaperStore()
    texts = {
        "match": PAPER,
        "conversion": PAPER.replace("初始浓度为 1000 mg/L", "初始浓度为 1 g/L"),
        "missing": PAPER.replace("，转速 100 rpm", ""),
        "ph": PAPER.replace("调至 3", "调至 7"),
        "foreign": (
            "A study outside this box\n\nAbstract\nWe measured a different quantity.\n\n"
            "2 Methods\nSamples were measured at 20 degrees.\n"
        ),
    }
    paper_ids: dict[str, str] = {}
    for key, text in texts.items():
        parsed = parse_pasted_text(text, box_id=OTHER_BOX if key == "foreign" else BOX)
        assert not parsed.failed, parsed.error
        papers.add(parsed)
        paper_ids[key] = parsed.paper.id

    datasets = DatasetStore()
    table = read_csv(CSV, box_id=BOX, name="吸附实验数据")
    datasets.add(table)
    foreign = read_csv("组别,读数\n甲,1.0\n乙,2.0\n", box_id=OTHER_BOX, name="他盒数据")
    datasets.add(foreign)

    context = resolve_box_context(BOX, user_id=USER, registry=registry)
    experiments = ExperimentStore(papers=papers)
    return Stack(
        papers=papers,
        datasets=datasets,
        experiments=experiments,
        analyses=AnalysisStore(),
        registry=registry,
        context=context,
        broker=EvidenceBroker(context=context, papers=papers, datasets=datasets),
        dataset_id=table.dataset.id,
        foreign_dataset_id=foreign.dataset.id,
        paper_ids=paper_ids,
        foreign_paper_id=paper_ids["foreign"],
    )


def _checks(result) -> list[dict]:
    return result.data["comparability_checks"]


def _by(result, dimension: str, item: str) -> dict:
    return next(
        check
        for check in _checks(result)
        if check["dimension"] == dimension and check["item"] == item
    )


def _paper_ids(value: dict) -> list[str]:
    return [str(value[0])]


# --- unit table --------------------------------------------------------------


def test_unit_table_is_explicit_and_never_crosses_families():
    assert conversion_rule("°C", "K").formula == "K = °C + 273.15"
    assert conversion_rule("mg/L", "g/L").apply(1000) == 1
    assert conversion_rule("mol/L", "mg/L") is None  # needs molar mass
    assert conversion_rule("mg/g", "%") is None
    assert normalize_unit("摄氏度") == "°C"
    assert normalize_unit("mg l-1") == "mg/L"
    assert normalize_unit("M") is None  # molarity or metre: ambiguous
    assert normalize_unit("FU") is None


# --- comparable --------------------------------------------------------------


def test_all_key_items_match_become_comparable(stack: Stack):
    result = stack.run(stack.request("match"))
    assert result.error is None, result.error
    assert result.data["comparability_status"] == "comparable"
    checks = _checks(result)
    assert {check["dimension"] for check in checks} == {
        "variable_meaning",
        "unit",
        "experimental_conditions",
        "measurement_method",
        "sample_scope",
    }
    for item in (
        "temperature",
        "contact_time",
        "ph",
        "adsorbent_dose",
        "agitation_speed",
        "solution_volume",
    ):
        check = _by(result, "experimental_conditions", item)
        assert check["status"] == "match", check
    # Non-blocking missing sample metadata is still shown explicitly.
    assert _by(result, "sample_scope", "sample_size")["status"] == "not_reported"
    analysis = result.data["analysis"]
    assert analysis["analysis_type"] == "comparability_check"
    assert analysis["box_id"] == BOX
    assert analysis["comparability_checks"] == checks
    stored = stack.analyses.get(analysis["id"], BOX)
    assert stored is not None and stored.comparability_checks
    reloaded = AnalysisResult.from_dict(stored.to_dict())
    assert reloaded.comparability_checks == stored.comparability_checks
    assert reloaded.comparability_status == stored.comparability_status
    for evidence_id in analysis["evidence_ids"]:
        assert stack.papers.span_in_box(evidence_id, BOX) is not None


# --- unit conversion ---------------------------------------------------------


def test_unit_difference_without_confirmation_stays_needs_confirmation(stack: Stack):
    result = stack.run(stack.request("conversion"))
    assert result.data["comparability_status"] == "needs_confirmation"
    check = _by(result, "unit", "initial_concentration")
    assert check["status"] == "conversion_required"
    assert check["conversion"]["formula"] == "g/L = mg/L × 0.001"
    assert check["conversion"]["applied"] is False
    assert "确认" in check["impact"] or "确认" in check["difference"]


def test_confirmed_conversion_is_applied_and_marked(stack: Stack):
    result = stack.run(
        stack.request(
            "conversion", conversions=[{"from_unit": "mg/L", "to_unit": "g/L", "confirmed": True}]
        )
    )
    assert result.data["comparability_status"] == "comparable"
    check = _by(result, "unit", "initial_concentration")
    assert check["status"] == "match"
    assert check["conversion"]["applied"] is True
    assert check["conversion"]["confirmed"] is True


# --- conditions --------------------------------------------------------------


def test_unreported_condition_is_not_treated_as_equal(stack: Stack):
    result = stack.run(stack.request("missing"))
    assert result.data["comparability_status"] == "needs_confirmation"
    check = _by(result, "experimental_conditions", "agitation_speed")
    assert check["status"] == "not_reported"
    assert check["right"]["value"] is None
    assert "未报告" in check["display"]["headline"]
    assert "转速" in result.data["analysis"]["summary"]


def test_condition_conflict_makes_the_result_not_comparable(stack: Stack):
    result = stack.run(stack.request("ph"))
    assert result.data["comparability_status"] == "not_comparable"
    check = _by(result, "experimental_conditions", "ph")
    assert check["status"] == "mismatch"
    assert "3" in check["difference"] and "7" in check["difference"]
    assert result.data["analysis"]["comparability_status"] == "not_comparable"


def test_compared_x_variable_is_not_a_confounding_condition(stack: Stack):
    result = stack.run(stack.request("match"))
    assert all(
        not (
            check["dimension"] == "experimental_conditions"
            and check["item"] == "initial_concentration"
        )
        for check in _checks(result)
    )
    assert any("自变量" in note for note in result.data["notes"])


def test_different_measurement_method_is_a_substantive_conflict(stack: Stack):
    result = stack.run(
        stack.request("match", context={"method": "柱实验", "sample": {"sample_type": "稻壳生物炭"}})
    )
    assert result.data["comparability_status"] == "not_comparable"
    check = _by(result, "measurement_method", "method")
    assert check["status"] == "mismatch"
    assert check["action"] == "stop"


# --- variable meaning --------------------------------------------------------


def test_same_names_with_unconfirmed_mapping_are_not_comparable(stack: Stack):
    unconfirmed = [{**item, "review_status": "pending"} for item in MAPPINGS]
    result = stack.run(stack.request("match", mappings=unconfirmed))
    assert result.data["comparability_status"] == "needs_confirmation"
    check = _by(result, "variable_meaning", "equilibrium_capacity")
    assert check["status"] == "needs_confirmation"
    assert "确认" in check["difference"]


def test_confirmed_mapping_cannot_equate_two_measurement_objects(stack: Stack):
    wrong = [
        MAPPINGS[0],
        {**MAPPINGS[1], "paper_variable_name": "removal_efficiency"},
    ]
    result = stack.run(stack.request("match", mappings=wrong))
    assert result.data["comparability_status"] == "not_comparable"
    meaning = _by(result, "variable_meaning", "equilibrium_capacity")
    assert meaning["status"] == "mismatch"
    unit = _by(result, "unit", "equilibrium_capacity")
    assert unit["status"] == "mismatch"
    assert "mass_ratio" in unit["difference"] and "percent" in unit["difference"]


# --- schema and evidence -----------------------------------------------------


def test_every_check_carries_both_sides_and_a_status(stack: Stack):
    result = stack.run(stack.request("match"))
    for check in _checks(result):
        assert check["dimension"] in {
            "variable_meaning",
            "unit",
            "experimental_conditions",
            "measurement_method",
            "sample_scope",
        }
        assert check["status"] in {
            "match",
            "conversion_required",
            "needs_confirmation",
            "mismatch",
            "not_reported",
        }
        assert check["left"]["side"] == "dataset"
        assert check["right"]["side"] == "paper"
        assert "evidence_ids" in check["left"]
        assert "evidence_ids" in check["right"]
        assert check["difference"]
        assert check["impact"]
        assert check["action"]
        assert check["display"]["headline"]
        if check["right"].get("status") == "reported":
            assert check["right"]["evidence_ids"], check
            assert check["evidence_ids"]


def test_data_summary_from_the_stored_analysis_is_reused(stack: Stack):
    table = stack.datasets.get(stack.dataset_id, BOX)
    stack.analyses.add(
        AnalysisResult(
            id="summary-analysis",
            box_id=BOX,
            title="描述统计",
            analysis_type="data_summary",
            dataset_ids=[stack.dataset_id],
            metrics=[
                {"name": "吸附量.n", "value": 3, "unit": None},
                {"name": "吸附量.mean", "value": 45.0, "unit": "mg/g"},
                {"name": "吸附量.min", "value": 30.2, "unit": "mg/g"},
                {"name": "吸附量.max", "value": 59.8, "unit": "mg/g"},
            ],
        )
    )
    result = stack.run(stack.request("match"))
    summaries = result.data["inputs"]["data_summaries"]
    assert any(
        item["column_name"] == "吸附量(mg/g)"
        and item["summary_source"]["kind"] == "analysis_result"
        and item["summary_source"]["analysis_id"] == "summary-analysis"
        for item in summaries
    )
    assert table.dataset.id == stack.dataset_id


# --- isolation ---------------------------------------------------------------


def test_foreign_paper_and_dataset_are_refused(stack: Stack):
    paper_miss = run_comparability_check(
        TaskRequest(
            box_id=BOX,
            question="核对",
            task_type="data_analysis",
            method="comparability_check",
            dataset_ids=[stack.dataset_id],
            paper_ids=[stack.foreign_paper_id],
            variable_mappings=MAPPINGS,
            user_id=USER,
        ),
        context=stack.context,
        broker=stack.broker,
        datasets=stack.datasets,
        experiments=stack.experiments,
        data_context=DATA_CONTEXT,
    )
    assert paper_miss.status.value == "failed"
    assert paper_miss.error.code == TASK_PAPER_NOT_IN_BOX
    assert paper_miss.data == {}

    dataset_miss = run_comparability_check(
        TaskRequest(
            box_id=BOX,
            question="核对",
            task_type="data_analysis",
            method="comparability_check",
            dataset_ids=[stack.foreign_dataset_id],
            paper_ids=[stack.paper_ids["match"]],
            variable_mappings=MAPPINGS,
            user_id=USER,
        ),
        context=stack.context,
        broker=stack.broker,
        datasets=stack.datasets,
        experiments=stack.experiments,
        data_context=DATA_CONTEXT,
    )
    assert dataset_miss.status.value == "failed"
    assert dataset_miss.error.code == TASK_DATASET_NOT_IN_BOX
    assert dataset_miss.data == {}


def test_foreign_experiment_card_is_refused(stack: Stack):
    parsed = stack.papers.paper_in_box(stack.foreign_paper_id, OTHER_BOX)
    assert parsed is not None
    run = extract_from_store(stack.papers, box_id=OTHER_BOX, paper_id=parsed.id)
    assert run.records
    foreign_card = run.records[0]
    # Put the card in the other box's experiment store.
    other_experiments = ExperimentStore(papers=stack.papers)
    other_experiments.add(foreign_card)

    result = run_comparability_check(
        TaskRequest(
            box_id=BOX,
            question="核对指定卡片",
            task_type="data_analysis",
            method="comparability_check",
            dataset_ids=[stack.dataset_id],
            experiment_info_ids=[foreign_card.id],
            variable_mappings=MAPPINGS,
            user_id=USER,
        ),
        context=stack.context,
        broker=stack.broker,
        datasets=stack.datasets,
        experiments=stack.experiments,  # the in-box store does not hold this card
        data_context=DATA_CONTEXT,
    )
    assert result.status.value == "failed"
    assert result.error.code == "CROSS_BOX_REFERENCE"
    assert result.data == {}


# --- task service integration ------------------------------------------------


def test_service_routes_comparability_check_and_persists(stack: Stack):
    service = TaskService(
        papers=stack.papers,
        datasets=stack.datasets,
        experiments=stack.experiments,
        analyses=stack.analyses,
        records=QAStore(),
        registry=stack.registry,
    )
    request = TaskRequest(
        box_id=BOX,
        user_id=USER,
        question="核对我的数据与论文条件是否可比",
        task_type="data_analysis",
        method="comparability_check",
        dataset_ids=[stack.dataset_id],
        paper_ids=[stack.paper_ids["match"]],
        variable_mappings=MAPPINGS,
        data_context=DATA_CONTEXT,
    )
    result = service.run(request)
    assert result.error is None, result.error
    assert result.data["comparability_status"] == "comparable"
    assert result.data["analysis"]["analysis_type"] == "comparability_check"
    stored = stack.analyses.get(result.data["analysis_id"], BOX)
    assert stored is not None and stored.comparability_checks
    assert result.qa_id
