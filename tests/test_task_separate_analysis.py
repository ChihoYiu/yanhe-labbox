"""任务 5.7 不可比时分开分析：分组、不可比原因、待补信息与拟合门控。

These tests drive the public handler and the routed service, then inspect the
structured rows. The brief's safety rule is the one asserted most: no common
statistic, common curve or cross-source fit may appear when the groups differ.
"""

from __future__ import annotations

import json

from labbox.boxscope import BoxRegistry
from labbox.experiments import ExperimentStore
from labbox.parsing import PaperStore, parse_pasted_text
from labbox.qa.store import QAStore
from labbox.tasks import (
    AnalysisResult,
    AnalysisStore,
    DatasetStore,
    TaskRequest,
    TaskService,
    read_csv,
)
from labbox.tasks.errors import TASK_DATASET_NOT_IN_BOX

BOX = "box-sep-0000-0000-0000-000000000001"
OTHER_BOX = "box-sep-0000-0000-0000-000000000002"
USER = "researcher-sep"

PAPER = """稻壳生物炭对亚甲基蓝的吸附

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度对去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，温度 25 摄氏度，pH 调至 3，反应时间 120 分钟。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。
拟二级动力学模型拟合优度为 0.999。

3. 讨论
本研究的局限是仅考察单一染料体系。
"""

CSV_MAIN = """组别,温度(℃),pH,初始浓度(mg/L),吸附量(mg/g)
对照组,25,3,50,30.2
对照组,25,3,100,45.1
对照组,25,3,150,59.8
改性组,25,7,50,50.3
改性组,25,7,100,65.4
改性组,25,7,150,79.9
"""

CSV_HOT = """组别,温度(℃),pH,初始浓度(mg/L),吸附量(mg/g)
对照组,35,3,50,31.2
对照组,35,3,100,46.1
对照组,35,3,150,60.8
"""

CSV_MG_ML = """温度(℃),pH,吸附量(mg/mL)
25,3,0.030
25,3,0.045
25,3,0.060
"""

CSV_MG_L = """温度(℃),pH,吸附量(mg/L)
25,3,30.0
25,3,45.0
25,3,60.0
"""

CSV_PERCENT = """温度(℃),pH,去除率(%)
25,3,60
25,3,75
25,3,90
"""

CSV_UNGROUPED = """组别,温度(℃),pH,吸附量(mg/g)
对照组,25,3,30.2
对照组,25,3,45.1
,25,3,50.3
"""


class Stack:
    def __init__(self, *, datasets: bool = True) -> None:
        self.registry = BoxRegistry()
        self.registry.create(name="分开分析盒子", owner_user_id=USER, box_id=BOX)
        self.registry.create(name="他盒", owner_user_id="other", box_id=OTHER_BOX)
        self.papers = PaperStore()
        self.datasets = DatasetStore()
        self.experiments = ExperimentStore(papers=self.papers)
        self.analyses = AnalysisStore()
        self.records = QAStore()
        self.service = TaskService(
            papers=self.papers,
            datasets=self.datasets,
            experiments=self.experiments,
            analyses=self.analyses,
            records=self.records,
            registry=self.registry,
        )
        self.table_ids: dict[str, str] = {}
        if datasets:
            self.add_dataset("数据一", CSV_MAIN)
        self.paper_id: str | None = None

    def add_dataset(self, name: str, csv_text: str, *, box_id: str = BOX) -> str:
        table = read_csv(csv_text, box_id=box_id, name=name)
        self.datasets.add(table)
        self.table_ids[name] = table.dataset.id
        return table.dataset.id

    def add_paper(self, text: str = PAPER, *, box_id: str = BOX) -> str:
        parsed = parse_pasted_text(text, box_id=box_id)
        assert not parsed.failed
        self.papers.add(parsed)
        self.paper_id = parsed.paper.id
        return parsed.paper.id

    def run(self, **kwargs):
        kwargs.setdefault("box_id", BOX)
        kwargs.setdefault("user_id", USER)
        kwargs.setdefault("question", "数据不可比，请分开分析")
        kwargs.setdefault("method", "separate_analysis")
        return self.service.run(TaskRequest(**kwargs))


def _mappings(dataset_id: str, *, group: bool = True, x: bool = True) -> list[dict]:
    out = [
        {
            "dataset_id": dataset_id,
            "role": "y",
            "column_name": "吸附量(mg/g)",
            "review_status": "confirmed",
        }
    ]
    if x:
        out.append(
            {
                "dataset_id": dataset_id,
                "role": "x",
                "column_name": "初始浓度(mg/L)",
                "review_status": "confirmed",
            }
        )
    if group:
        out.append({"dataset_id": dataset_id, "role": "group", "column_name": "组别"})
    return out


def _groups(result) -> list[dict]:
    return result.data["analysis_groups"]


# --- no merged statistics ---------------------------------------------------


def test_routing_infers_separate_analysis_from_the_request_wording():
    stack = Stack()
    main = stack.table_ids["数据一"]
    result = stack.run(
        question="比较两组数据，但条件不可比，请分开分析",
        method=None,
        dataset_ids=[main],
        variable_mappings=_mappings(main),
    )
    assert result.error is None, result.error
    assert result.data["analysis"]["analysis_type"] == "separate_analysis"
    assert len(_groups(result)) == 2


def test_different_conditions_and_sources_are_never_merged():
    stack = Stack()
    stack.add_paper()
    hot = stack.add_dataset("数据二", CSV_HOT)
    main = stack.table_ids["数据一"]
    result = stack.run(
        dataset_ids=[main, hot],
        paper_ids=[stack.paper_id],
        variable_mappings=[*_mappings(main), *_mappings(hot)],
    )

    assert result.status.value == "completed"
    analysis = result.data["analysis"]
    assert analysis["analysis_type"] == "separate_analysis"
    assert analysis["comparability_status"] in ("not_comparable", "needs_confirmation")
    assert result.data["merged_estimate"] is False
    assert result.data["fit_executed"] is False
    assert result.data["cross_group_comparison"] is False
    json.dumps(result.data, ensure_ascii=False)

    groups = _groups(result)
    assert len(groups) >= 4  # 数据一 two groups + 数据二 one group + paper card
    assert len({group["group_id"] for group in groups}) == len(groups)
    labels = {group["label"] for group in groups}
    assert any("数据一" in label and "对照组" in label for label in labels)
    assert any("数据二" in label for label in labels)

    # Every chart is one group only, and every series keeps its source, unit and n.
    for group in groups:
        if group["source_type"] == "dataset" and group["statistics"].get("n"):
            assert group["sample_size"] == group["statistics"]["n"]
        for chart in group["charts"]:
            assert chart["series"], chart
            assert chart["x_axis"].get("name") and chart["y_axis"].get("name")
            assert chart["unit"] is not None
            assert len({series.get("group") for series in chart["series"]}) == 1
            for series in chart["series"]:
                assert series.get("group")
                assert series.get("source_type") in ("dataset", "experiment_info")
                assert series.get("dataset_id") or series.get("paper_id")
                assert series.get("n") is not None
                assert series.get("value_range") or series.get("y_range")

    # No metric is a cross-group pooled mean or a fit parameter.
    metrics = analysis["metrics"]
    assert metrics
    for metric in metrics:
        assert metric.get("group")
        assert metric.get("source_type") in ("dataset", "experiment_info")
        assert not str(metric.get("name", "")).startswith("slope")

    reasons = result.data["separation_reasons"]
    required_ids = {
        item["item_id"] for item in result.data["required_information"]
    }
    for group in groups:
        assert set(group["required_information_ids"]) <= required_ids
    for reason in reasons:
        assert set(reason["required_information_ids"]) <= required_ids
    dimensions = {reason["dimension"] for reason in reasons}
    assert "source" in dimensions
    assert "experimental_conditions" in dimensions
    assert any(
        reason["item"] == "temperature" and reason["status"] == "mismatch"
        for reason in reasons
    )
    temperature = next(
        reason for reason in reasons if reason["item"] == "temperature"
    )
    for group_value in temperature["groups"]:
        assert group_value.get("values")
        assert group_value.get("unit")
    for reason in reasons:
        assert reason["groups"], reason
        assert reason["impact"]
        assert reason["source_refs"]


def test_convertible_unit_difference_is_needs_confirmation_not_a_conversion():
    stack = Stack(datasets=False)
    tube = stack.add_dataset("管式数据", CSV_MG_ML)
    flask = stack.add_dataset("瓶式数据", CSV_MG_L)
    result = stack.run(
        dataset_ids=[tube, flask],
        variable_mappings=[
            {"dataset_id": tube, "role": "y", "column_name": "吸附量(mg/mL)"},
            {"dataset_id": flask, "role": "y", "column_name": "吸附量(mg/L)"},
        ],
    )
    assert result.error is None, result.error
    assert result.data["comparability_status"] == "needs_confirmation"
    reason = next(
        item for item in result.data["separation_reasons"] if item["dimension"] == "unit"
    )
    assert reason["status"] == "conversion_required"
    assert "mg/mL" in reason["difference"] and "mg/L" in reason["difference"]
    assert any(
        item["field"] == "variable_mappings" and "merge" in item["blocks"]
        for item in result.data["required_information"]
    )
    # The original values stay in their own units; no converted common mean appears.
    assert all(
        metric.get("unit") in ("mg/mL", "mg/L", None) for metric in result.data["analysis"]["metrics"]
    )


def test_confirmed_conversion_removes_only_the_unit_blocker():
    stack = Stack(datasets=False)
    tube = stack.add_dataset("管式数据", CSV_MG_ML)
    flask = stack.add_dataset("瓶式数据", CSV_MG_L)
    result = stack.run(
        dataset_ids=[tube, flask],
        variable_mappings=[
            {"dataset_id": tube, "role": "y", "column_name": "吸附量(mg/mL)"},
            {"dataset_id": flask, "role": "y", "column_name": "吸附量(mg/L)"},
        ],
        unit_conversions=[
            {"from_unit": "mg/mL", "to_unit": "mg/L", "confirmed": True}
        ],
    )
    assert result.error is None, result.error
    # Units are not silently merged into one common column; the groups stay separate.
    assert result.data["comparability_status"] == "needs_confirmation"
    assert not any(
        item["dimension"] == "unit" for item in result.data["separation_reasons"]
    )
    # Source provenance still keeps them apart, and the original units remain.
    assert any(
        item["dimension"] == "source" for item in result.data["separation_reasons"]
    )
    assert {
        series.get("unit")
        for group in _groups(result)
        for chart in group.get("charts", [])
        for series in chart.get("series", [])
    } == {"mg/mL", "mg/L"}


def test_different_quantities_and_units_are_marked_not_comparable():
    stack = Stack(datasets=False)
    capacity = stack.add_dataset("容量数据", CSV_MG_L.replace("吸附量(mg/L)", "吸附量(mg/g)"))
    removal = stack.add_dataset("去除率数据", CSV_PERCENT)
    result = stack.run(
        dataset_ids=[capacity, removal],
        variable_mappings=[
            {"dataset_id": capacity, "role": "y", "column_name": "吸附量(mg/g)"},
            {"dataset_id": removal, "role": "y", "column_name": "去除率(%)"},
        ],
    )
    assert result.status.value == "completed"
    assert result.data["comparability_status"] == "not_comparable"
    dimensions = {item["dimension"] for item in result.data["separation_reasons"]}
    assert "variable_meaning" in dimensions
    assert "unit" in dimensions
    assert all(
        "slope" not in str(metric.get("name")) for metric in result.data["analysis"]["metrics"]
    )


# --- paper summaries are not observations ----------------------------------


def test_paper_summary_group_is_summary_only_and_fit_is_blocked():
    stack = Stack()
    stack.add_paper()
    main = stack.table_ids["数据一"]
    result = stack.run(
        dataset_ids=[main],
        paper_ids=[stack.paper_id],
        variable_mappings=_mappings(main),
    )
    assert result.error is None, result.error
    paper_groups = [
        group for group in _groups(result) if group["analysis_basis"] == "reported_summary"
    ]
    assert len(paper_groups) == 1
    paper_group = paper_groups[0]
    assert paper_group["fit_state"] == "blocked"
    codes = {item["code"] for item in paper_group["fit_blocking_reasons"]}
    assert "FIT_SOURCE_IS_SUMMARY" in codes
    assert "FIT_NO_RAW_OBSERVATIONS" in codes
    assert paper_group["charts"] == [] or all(
        series.get("observation_type") == "reported_summary"
        for chart in paper_group["charts"]
        for series in chart["series"]
    )
    assert any(
        item["field"] == "fit_data" and "fit" in item["blocks"]
        for item in result.data["required_information"]
    )
    assert any(
        item["dimension"] == "data_availability"
        and item["status"] == "reported_summary"
        for item in result.data["separation_reasons"]
    )
    # Paper evidence is traceable within the box; no fit parameter is produced.
    assert paper_group["evidence_ids"]
    for evidence_id in paper_group["evidence_ids"]:
        assert stack.papers.span_in_box(evidence_id, BOX) is not None
    assert result.data["fit_executed"] is False
    assert all(
        "slope" not in str(metric.get("name")) for metric in result.data["analysis"]["metrics"]
    )


def test_paper_only_separate_analysis_uses_the_card_summary():
    stack = Stack(datasets=False)
    stack.add_paper()
    result = stack.run(paper_ids=[stack.paper_id])
    assert result.error is None, result.error
    assert result.status.value in ("completed", "partial")
    analysis = result.data["analysis"]
    assert analysis["analysis_type"] == "separate_analysis"
    assert analysis["dataset_ids"] == []
    assert analysis["paper_ids"] == [stack.paper_id]
    assert len(_groups(result)) == 1
    group = _groups(result)[0]
    assert group["analysis_basis"] == "reported_summary"
    assert group["reported_values"]
    assert group["evidence_ids"]


def test_paper_only_separate_analysis_needs_no_dataset_store():
    registry = BoxRegistry()
    registry.create(name="只有论文的盒子", owner_user_id=USER, box_id=BOX)
    papers = PaperStore()
    parsed = parse_pasted_text(PAPER, box_id=BOX)
    papers.add(parsed)
    service = TaskService(
        papers=papers,
        datasets=None,
        experiments=ExperimentStore(papers=papers),
        analyses=AnalysisStore(),
        records=QAStore(),
        registry=registry,
    )
    result = service.run(
        TaskRequest(
            box_id=BOX,
            user_id=USER,
            question="只有论文，请分开分析",
            method="separate_analysis",
            paper_ids=[parsed.paper.id],
        )
    )
    assert result.error is None, result.error
    assert result.status.value in ("completed", "partial")
    assert result.data["analysis"]["analysis_type"] == "separate_analysis"
    assert result.data["analysis_groups"][0]["analysis_basis"] == "reported_summary"


# --- fit gate ---------------------------------------------------------------


def test_fit_state_is_awaiting_confirmation_and_no_slope_is_computed():
    stack = Stack(datasets=False)
    dataset = stack.add_dataset(
        "带自变量数据",
        """温度(℃),pH,初始浓度(mg/L),吸附量(mg/g)
25,3,50,30.2
25,3,100,45.1
25,3,150,59.8
""",
    )
    result = stack.run(
        dataset_ids=[dataset],
        variable_mappings=[
            {"dataset_id": dataset, "role": "x", "column_name": "初始浓度(mg/L)"},
            {"dataset_id": dataset, "role": "y", "column_name": "吸附量(mg/g)"},
        ],
    )
    assert result.error is None, result.error
    group = _groups(result)[0]
    assert group["fit_state"] == "awaiting_confirmation"
    assert group["fit_preflight"] and group["fit_preflight"]["fingerprint"]
    assert group["fit_preflight"]["snapshot"]["fingerprint"] == group["fit_preflight"]["fingerprint"]
    assert group["fit_confirmations_required"]
    assert result.data["fit_executed"] is False
    metrics = result.data["analysis"]["metrics"]
    assert metrics
    assert all("slope" not in str(metric.get("name")) for metric in metrics)
    assert not any(metric.get("name") == "slope" for metric in metrics)


# --- missing group identity and isolation ----------------------------------


def test_rows_without_a_group_label_form_their_own_unconfirmed_group():
    stack = Stack(datasets=False)
    dataset = stack.add_dataset("缺组标识数据", CSV_UNGROUPED)
    result = stack.run(
        dataset_ids=[dataset],
        variable_mappings=[
            {"dataset_id": dataset, "role": "y", "column_name": "吸附量(mg/g)"},
            {"dataset_id": dataset, "role": "group", "column_name": "组别"},
        ],
    )
    assert result.error is None, result.error
    ungrouped = [
        group for group in _groups(result) if group["selection"].get("ungrouped")
    ]
    assert len(ungrouped) == 1
    assert "未标注" in ungrouped[0]["label"]
    reason = next(
        item
        for item in result.data["separation_reasons"]
        if item["item"] == "group_identity"
    )
    assert reason["status"] == "unknown"
    assert reason["groups"][0]["group_id"] == ungrouped[0]["group_id"]
    assert any(
        item["field"] == "group_identity" for item in result.data["required_information"]
    )


def test_a_missing_condition_value_inside_a_group_is_not_treated_as_equal():
    stack = Stack(datasets=False)
    dataset = stack.add_dataset(
        "条件缺失数据",
        """组别,温度(℃),pH,吸附量(mg/g)
对照组,25,3,30.2
对照组,,3,45.1
改性组,25,7,50.3
""",
    )
    result = stack.run(
        dataset_ids=[dataset],
        variable_mappings=[
            {"dataset_id": dataset, "role": "y", "column_name": "吸附量(mg/g)"},
            {"dataset_id": dataset, "role": "group", "column_name": "组别"},
        ],
    )
    assert result.error is None, result.error
    control = next(
        group for group in _groups(result) if group["label"].endswith("对照组")
    )
    temperature = next(
        item for item in control["conditions"] if item["name"] == "temperature"
    )
    assert temperature["status"] == "unknown"
    reason = next(
        item
        for item in result.data["separation_reasons"]
        if item["dimension"] == "experimental_conditions"
        and item["item"] == "temperature"
    )
    assert reason["status"] == "unknown"
    assert any(
        group_value.get("status") == "unknown"
        for group_value in reason["groups"]
        if group_value.get("group_id") == control["group_id"]
    )


def test_another_box_dataset_never_runs():
    stack = Stack(datasets=False)
    foreign = stack.add_dataset("他盒数据", CSV_MG_L, box_id=OTHER_BOX)
    result = stack.run(
        dataset_ids=[foreign],
        variable_mappings=[
            {"dataset_id": foreign, "role": "y", "column_name": "吸附量(mg/L)"}
        ],
    )
    assert result.status.value == "failed"
    assert result.error.code == TASK_DATASET_NOT_IN_BOX
    assert result.data == {}


# --- persistence ------------------------------------------------------------


def test_cli_demo_runs(capsys):
    from labbox.tasks.separate_cli import main

    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "分开分析" in out
    assert "fit_executed=False" in out
    assert "required" in out


def test_analysis_result_round_trips_with_separate_fields():
    result = AnalysisResult(
        id="analysis-1",
        box_id=BOX,
        title="分组分别分析",
        analysis_type="separate_analysis",
        comparability_status="needs_confirmation",
        analysis_groups=[{"group_id": "g1", "label": "组一"}],
        separation_reasons=[{"reason_id": "r1", "dimension": "unit"}],
        required_information=[{"item_id": "i1", "field": "variable_mappings"}],
    )
    raw = json.loads(json.dumps(result.to_dict(), ensure_ascii=False))
    restored = AnalysisResult.from_dict(raw)
    assert restored.to_dict() == raw
    assert restored.analysis_groups == result.analysis_groups
    assert restored.separation_reasons == result.separation_reasons
    assert restored.required_information == result.required_information
