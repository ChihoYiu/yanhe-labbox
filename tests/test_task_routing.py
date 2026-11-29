"""任务 4.5 路由：八条规则、混合计划与「不猜测」的拒绝。

These tests call `route()` directly, so a failure names the rule that broke rather
than a downstream handler. Material is built from pasted manuscripts, so the
workspace is the same object the service would hand to the router.
"""

from __future__ import annotations

import pytest

from labbox.parsing import PaperStore, parse_pasted_text
from labbox.tasks import (
    TASK_INPUT_REQUIRED,
    TASK_UNSUPPORTED_TASK_TYPE,
    TaskError,
    TaskRequest,
    TaskService,
    TaskWorkspace,
    classify,
    route,
    split_segments,
)

from conftest import GROUP_MAPPINGS, PB_PAPER, TASK_BOX, ZH_PAPER


def _workspace(*texts: str) -> TaskWorkspace:
    papers = PaperStore()
    for text in texts:
        parsed = parse_pasted_text(text, box_id=TASK_BOX)
        assert not parsed.failed
        papers.add(parsed)
    return TaskWorkspace(papers=papers)


def _ids(workspace: TaskWorkspace) -> list[str]:
    return [paper.id for paper in workspace.papers.papers(TASK_BOX)]


# --- rules 2-6 ---------------------------------------------------------------


def test_rule_two_csv_or_statistics_beats_a_bare_comparison():
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="用我的数据比较两组的吸附量差异"),
        _workspace(ZH_PAPER, PB_PAPER),
    )
    assert decision.task_type == "data_analysis"
    assert "我的数据" in decision.matched_terms


def test_rule_three_comparing_papers_routes_to_paper_comparison():
    workspace = _workspace(ZH_PAPER, PB_PAPER)
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="比较两篇论文的实验条件"), workspace
    )
    assert decision.task_type == "paper_comparison"
    assert decision.needs_user_input is False
    assert len(decision.sub_tasks[0].request.paper_ids) == 2


def test_rule_four_extraction_request_routes_to_experiment_extraction():
    workspace = _workspace(ZH_PAPER)
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="提取这篇论文的实验条件"), workspace
    )
    assert decision.task_type == "experiment_extraction"
    assert decision.sub_tasks[0].request.paper_ids == _ids(workspace)


def test_rule_five_summary_request_routes_to_paper_summary():
    workspace = _workspace(ZH_PAPER)
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="总结这篇论文的主要发现"), workspace
    )
    assert decision.task_type == "paper_summary"


def test_rule_six_general_material_question_routes_to_box_qa():
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="论文里关于 pH 是怎么说的？"),
        _workspace(ZH_PAPER),
    )
    assert decision.task_type == "box_qa"


def test_rule_one_explicit_selection_wins_over_wording():
    workspace = _workspace(ZH_PAPER)
    decision = route(
        TaskRequest(
            box_id=TASK_BOX,
            question="比较两篇论文的实验条件",  # wording says comparison
            task_type="box_qa",  # the selection wins
        ),
        workspace,
    )
    assert decision.task_type == "box_qa"
    assert decision.rule == "explicit_selection"


def test_unknown_explicit_selection_is_refused_not_guessed():
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="随便", task_type="make_coffee"),
        _workspace(ZH_PAPER),
    )
    assert decision.task_type is None
    assert decision.needs_user_input
    assert decision.rule == "explicit_selection_unknown"


# --- rule 7: mixed requests --------------------------------------------------


def test_rule_seven_mixed_request_becomes_an_ordered_plan():
    workspace = _workspace(ZH_PAPER, PB_PAPER)
    paper_ids = _ids(workspace)
    decision = route(
        TaskRequest(
            box_id=TASK_BOX,
            question="总结这两篇论文的主要发现，然后比较这两篇论文的实验条件",
            paper_ids=paper_ids,
        ),
        workspace,
    )
    assert decision.is_plan
    assert [task.task_type for task in decision.sub_tasks] == [
        "paper_summary",
        "paper_comparison",
    ]
    # Each step keeps its own wording, and the plan does not drop the paper ids.
    assert decision.sub_tasks[0].request.segment.startswith("总结")
    assert decision.sub_tasks[1].request.segment.startswith("比较")
    assert all(task.request.paper_ids == paper_ids for task in decision.sub_tasks)


def test_segments_split_on_connectives():
    assert split_segments("总结这篇论文，然后比较两篇论文的实验条件") == [
        "总结这篇论文",
        "比较两篇论文的实验条件",
    ]


# --- rule 8: stop instead of guessing ----------------------------------------


def test_rule_eight_undetermined_request_asks_for_the_task_type():
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="帮我处理一下"), _workspace(ZH_PAPER)
    )
    assert decision.task_type is None
    assert decision.rule == "no_signal"
    assert [item.field for item in decision.needs_input] == ["task_type"]
    assert {option["value"] for option in decision.needs_input[0].options} >= {
        "paper_summary",
        "data_analysis",
    }


def test_rule_eight_tied_signals_ask_instead_of_picking():
    # 比较 and 提取 match equally on a request that names no material at all.
    ranked = classify("比较并提取这些内容")
    assert len(ranked) > 1 and ranked[0][1] == ranked[1][1]
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="比较并提取这些内容"), _workspace(ZH_PAPER)
    )
    assert decision.task_type is None
    assert decision.rule == "ambiguous_signals"
    assert decision.candidates


def test_comparison_with_fewer_than_two_papers_asks_for_another():
    workspace = _workspace(ZH_PAPER)
    decision = route(
        TaskRequest(box_id=TASK_BOX, question="比较两篇论文的实验条件"), workspace
    )
    assert decision.task_type == "paper_comparison"
    assert decision.needs_user_input
    assert decision.needs_input[0].field == "paper_ids"
    assert decision.needs_input[0].options


def test_missing_mapping_is_not_inferred_when_several_columns_fit(task_stack):
    decision = route(
        task_stack.request(question="用我的数据做个统计分析"),
        TaskWorkspace(
            papers=task_stack.papers,
            datasets=task_stack.datasets,
            experiments=task_stack.experiments,
            registry=task_stack.registry,
        ),
        box_id=TASK_BOX,
    )
    assert decision.task_type == "data_analysis"
    assert decision.needs_user_input
    assert decision.needs_input[0].field.startswith("variable_mappings")
    assert len(decision.needs_input[0].options) == 3


def test_dataset_of_another_box_keeps_the_isolation_refusal_code(task_stack):
    decision = route(
        task_stack.request(
            question="用我的数据做分组比较",
            dataset_ids=[task_stack.names.foreign_dataset],
            variable_mappings=GROUP_MAPPINGS,
        ),
        TaskWorkspace(papers=task_stack.papers, datasets=task_stack.datasets),
        box_id=TASK_BOX,
    )
    assert decision.needs_user_input
    assert decision.error_code == "TASK_DATASET_NOT_IN_BOX"


# --- service-level refusal wording -------------------------------------------


def test_refusal_uses_the_shared_error_contract(task_stack):
    result = task_stack.service.run(task_stack.request(question="帮我处理一下"))
    assert result.status.value == "failed"
    assert result.error is not None
    assert result.error.code in ("TASK_TYPE_UNDETERMINED", TASK_INPUT_REQUIRED)
    assert result.error.retryable is False
    assert result.needs_input
    assert result.error.details["missing"] == [item.field for item in result.needs_input]


def test_unsupported_task_type_keeps_its_code(task_stack):
    result = task_stack.service.run(
        task_stack.request(question="随便", task_type="make_coffee")
    )
    assert result.error is not None
    assert result.error.code == TASK_UNSUPPORTED_TASK_TYPE
    assert result.needs_input[0].field == "task_type"


def test_task_error_marks_input_codes_as_not_retryable():
    from labbox.tasks import TASK_NEEDS_TWO_PAPERS

    assert TaskError(TASK_NEEDS_TWO_PAPERS).retryable is False
    assert TaskError(TASK_NEEDS_TWO_PAPERS).asks_for_input is True
    assert TaskError(TASK_INPUT_REQUIRED).error_info.code == TASK_INPUT_REQUIRED


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("用我的数据做线性拟合", "data_analysis"),
        ("对比两篇论文的点位差异", "paper_comparison"),
        ("提取这篇论文的变量和步骤", "experiment_extraction"),
        ("这篇论文讲了什么", "paper_summary"),
        ("为什么吸附量会随温度变化？", "box_qa"),
    ],
)
def test_rule_table(question, expected, task_stack):
    decision = route(
        task_stack.request(question=question),
        TaskWorkspace(papers=task_stack.papers, datasets=task_stack.datasets),
        box_id=TASK_BOX,
    )
    assert decision.task_type == expected
