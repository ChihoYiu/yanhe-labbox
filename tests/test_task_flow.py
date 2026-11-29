"""任务 4.5 处理器与 TaskService：结构、证据、隔离与持久化。

Each test drives `TaskService.run` — the one entry point the UI calls — and then
checks the structured payload, because the brief asks for 可核对的字段, not for a
sentence that merely looks like a summary.
"""

from __future__ import annotations

import json

import make_samples
from labbox.parsing import parse_pdf_bytes
from labbox.tasks import (
    TASK_ANALYSIS_PRECONDITION_FAILED,
    TASK_COLUMN_NOT_FOUND,
    TASK_DATASET_NOT_IN_BOX,
    TASK_PAPER_NOT_IN_BOX,
)

from conftest import (
    FIT_MAPPINGS,
    GROUP_MAPPINGS,
    TASK_BOX,
    TASK_OTHER_BOX,
    TASK_OTHER_USER,
)


def _verbatim(text: str, source: str) -> bool:
    return " ".join(text.split()) in " ".join(source.split())


# --- paper_summary -----------------------------------------------------------


def test_summary_fields_carry_their_own_verbatim_citation(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            task_type="paper_summary",
            question="总结这篇论文",
            paper_ids=[task_stack.names.zh],
        )
    )
    assert result.status.value == "completed"
    summary = result.data["summaries"][0]
    assert summary["paper_id"] == task_stack.names.zh
    for field in ("research_question", "methods", "key_findings", "limitations"):
        assert summary[field], field
        assert summary["missing_fields"] == []

    spans = {
        span.id: span
        for span in task_stack.papers.spans(TASK_BOX, paper_id=task_stack.names.zh)
    }
    claims = [summary["research_question"], *summary["methods"], *summary["key_findings"],
              *summary["limitations"]]
    for claim in claims:
        assert claim["kind"] == "paper_fact"
        assert claim["evidence_ids"]
        source = spans[claim["evidence_ids"][0]]
        assert _verbatim(claim["text"], source.text)
    assert {citation.evidence_id for citation in result.citations} == {
        evidence_id for claim in claims for evidence_id in claim["evidence_ids"]
    }


def test_summary_leaves_an_unreported_field_empty(task_stack):
    from labbox.parsing import parse_pasted_text

    parsed = parse_pasted_text(
        "A paper with only results.\n\nResults\nRemoval reached 40 percent in the batch test.",
        box_id=TASK_BOX,
    )
    task_stack.papers.add(parsed)
    result = task_stack.service.run(
        task_stack.request(
            task_type="paper_summary",
            question="总结这篇论文",
            paper_ids=[parsed.paper.id],
        )
    )
    assert result.status.value == "partial"
    summary = result.data["summaries"][0]
    assert summary["methods"] == []
    assert "方法" in summary["missing_fields"]
    assert any("字段留空" in warning for warning in result.warnings)


def test_summary_refuses_a_paper_of_another_box(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            task_type="paper_summary",
            question="总结这篇论文",
            paper_ids=[task_stack.names.foreign],
        )
    )
    assert result.status.value == "failed"
    assert result.error.code == TASK_PAPER_NOT_IN_BOX
    assert result.citations == []
    assert result.data == {}


# --- experiment_extraction ---------------------------------------------------


def test_extraction_returns_records_with_field_evidence(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            task_type="experiment_extraction",
            question="提取实验条件",
            paper_ids=[task_stack.names.pb],
        )
    )
    assert result.status.value in ("completed", "partial")
    assert result.data["experiment_info_ids"]
    record = task_stack.experiments.list(TASK_BOX, paper_id=task_stack.names.pb)[0]
    assert record.box_id == TASK_BOX
    assert record.review_status != "confirmed"  # machine output is never pre-confirmed

    span_ids = {
        span.id for span in task_stack.papers.spans(TASK_BOX, paper_id=task_stack.names.pb)
    }
    values = record.entries()
    assert values
    for value in values:
        # A field without a source never reaches the result: 缺失留空，不补造.
        assert value.evidence_ids, value.name
        assert set(value.evidence_ids) <= span_ids
    assert record.conditions and any(v.name == "temperature" for v in record.conditions)
    assert all(citation.evidence_id in span_ids for citation in result.citations)


def test_extraction_flags_ambiguous_values_for_review(task_stack):
    parsed = parse_pdf_bytes(make_samples.experiment_paper_pdf(), box_id=TASK_BOX)
    assert not parsed.failed
    task_stack.papers.add(parsed)
    result = task_stack.service.run(
        task_stack.request(
            task_type="experiment_extraction",
            question="提取实验条件",
            paper_ids=[parsed.paper.id],
        )
    )
    assert result.status.value in ("completed", "partial")
    records = task_stack.experiments.list(TASK_BOX, paper_id=parsed.paper.id)
    flagged = [
        value
        for record in records
        for value in record.entries()
        if value.review_status == "needs_review"
    ]
    assert flagged, "range/approximate values must be marked 待核对"
    # The original wording is kept next to the flag; nothing is rounded to a single number.
    assert any(
        "to" in (value.raw_value or "").lower()
        or "±" in (value.raw_value or "")
        or "about" in (value.raw_value or "").lower()
        or "above" in (value.raw_value or "").lower()
        for value in flagged
    )


def test_extraction_reuses_stored_cards_instead_of_reextracting(task_stack):
    first = task_stack.service.run(
        task_stack.request(
            task_type="experiment_extraction",
            question="提取实验条件",
            paper_ids=[task_stack.names.zh],
        )
    )
    second = task_stack.service.run(
        task_stack.request(
            task_type="experiment_extraction",
            question="提取实验条件",
            paper_ids=[task_stack.names.zh],
        )
    )
    assert first.data["experiment_info_ids"] == second.data["experiment_info_ids"]
    assert second.data["reused_stored_cards"] == 1


# --- paper_comparison --------------------------------------------------------


def _comparison(task_stack):
    return task_stack.service.run(
        task_stack.request(
            question="比较两篇论文的实验条件",
            paper_ids=[task_stack.names.zh, task_stack.names.pb],
        )
    )


def test_comparison_lists_dimensions_units_values_and_sources(task_stack):
    result = _comparison(task_stack)
    assert result.status.value in ("partial", "completed")
    rows = result.data["comparison_dimensions"]
    assert rows
    for row in rows:
        assert row["name"] and row["kind"]
        for value in row["values"]:
            assert value["paper_id"] in (task_stack.names.zh, task_stack.names.pb)
            assert value["raw_value"]
            assert value["evidence_ids"]
    dimensions = {row["name"]: row for row in rows}
    assert {"temperature", "contact_time"} <= set(dimensions)


def test_comparison_refuses_a_numeric_conclusion_on_unit_clash(task_stack):
    result = _comparison(task_stack)
    comparison = result.data["comparison"]
    dose = next(row for row in comparison["comparison_dimensions"] if row["name"] == "adsorbent_dose")
    assert dose["comparability"] == "not_comparable"
    assert any("单位" in reason for reason in dose["reasons"])
    assert comparison["conclusion_allowed"] is False
    assert comparison["per_paper_reports"]
    assert any("未判断材料优劣" in warning for warning in result.warnings)


def test_comparison_is_persisted_as_an_analysis_result(task_stack):
    result = _comparison(task_stack)
    analysis_id = result.data["analysis_result_id"]
    stored = task_stack.analyses.get(analysis_id, TASK_BOX)
    assert stored is not None
    assert stored.analysis_type == "paper_comparison"
    assert stored.comparison_dimensions
    assert stored.box_id == TASK_BOX
    assert stored.experiment_info_ids


# --- data_analysis -----------------------------------------------------------


def _analysis(task_stack, mappings, method_text):
    return task_stack.service.run(
        task_stack.request(
            question=method_text,
            dataset_ids=[task_stack.names.dataset],
            variable_mappings=mappings,
        )
    )


def test_group_comparison_runs_the_existing_statistics_code(task_stack):
    result = _analysis(task_stack, GROUP_MAPPINGS, "用我的数据比较对照组的吸附量差异是否显著")
    assert result.error is None
    analysis = result.data["analysis"]
    assert result.data["computed_by"] == "labbox.tasks.statistics"
    assert analysis["analysis_type"] == "group_comparison"
    metric = next(
        item for item in analysis["metrics"] if item["name"].startswith("p_value")
    )
    assert 0.0 <= metric["value"] <= 1.0
    assert result.answer and "对照组" in result.answer
    stored = task_stack.analyses.get(analysis["id"], TASK_BOX)
    assert stored is not None and stored.method == "group_comparison"


def test_linear_fit_preflights_then_runs_after_confirmation(task_stack):
    result = _analysis(task_stack, FIT_MAPPINGS, "用初始浓度和吸附量做线性拟合")
    preflight = result.data["fit_preflight"]
    assert preflight["fit_state"] == "awaiting_confirmation"
    assert result.data["fit_executed"] is False
    assert result.data["analysis"]["metrics"] == []  # no fit code ran

    confirmation = _fit_confirmation(preflight, result.data["analysis_id"])
    confirmed = task_stack.service.confirm_fit(
        TASK_BOX,
        result.data["analysis_id"],
        confirmation,
        user_id="researcher-fixture",
    )
    assert confirmed.status.value in ("completed", "partial")
    analysis = confirmed.data["analysis"]
    assert analysis["analysis_type"] == "curve_fit"
    assert analysis["fit_state"] == "completed"
    slope = next(item for item in analysis["metrics"] if item.get("name") == "slope")
    intercept = next(item for item in analysis["metrics"] if item.get("name") == "intercept")
    assert isinstance(slope["value"], float) and isinstance(intercept["value"], float)
    assert slope["value"] > 0
    assert analysis["fit_confirmation"]["fingerprint"] == preflight["snapshot"]["fingerprint"]


def _fit_confirmation(preflight, analysis_id):
    variables = preflight["variables"]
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
    return {
        "confirmed": True,
        "fingerprint": preflight["snapshot"]["fingerprint"],
        "preflight_id": preflight["preflight_id"],
        "box_id": TASK_BOX,
        "model": preflight["model"]["name"],
        "confirmed_items": [item["id"] for item in preflight["confirmations_required"]],
        "mappings": mappings,
        "group_by": (preflight.get("grouping") or {}).get("column_name"),
    }


def test_mapping_to_a_missing_column_is_refused(task_stack):
    result = _analysis(
        task_stack,
        [{"role": "group", "column_name": "不存在的列"}, *GROUP_MAPPINGS[1:]],
        "用我的数据比较两组的吸附量",
    )
    assert result.status.value == "failed"
    assert result.error.code == TASK_COLUMN_NOT_FOUND
    assert result.needs_input[0].field.startswith("variable_mappings")
    assert result.needs_input[0].options


def test_non_numeric_value_column_is_refused(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            question="用我的数据做分组比较",
            dataset_ids=[task_stack.names.dataset],
            variable_mappings=[
                {"role": "group", "column_name": "组别"},
                {"role": "value", "column_name": "组别"},
            ],
        )
    )
    assert result.status.value == "failed"
    assert result.error.code == TASK_ANALYSIS_PRECONDITION_FAILED


def test_dataset_of_another_box_never_runs(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            question="用我的数据做分组比较",
            dataset_ids=[task_stack.names.foreign_dataset],
            variable_mappings=GROUP_MAPPINGS,
        )
    )
    assert result.status.value == "failed"
    assert result.error.code == TASK_DATASET_NOT_IN_BOX
    assert result.data == {}


# --- box_qa ------------------------------------------------------------------


def test_box_qa_answer_reuses_the_grounded_service(task_stack):
    result = task_stack.service.run(
        task_stack.request(question="去除率、平衡吸附量？")
    )
    assert result.status.value in ("completed", "partial")
    assert result.citations and result.claims
    for citation in result.citations:
        assert task_stack.papers.span_in_box(citation.evidence_id, TASK_BOX) is not None
    record = task_stack.records.get(result.qa_id, box_id=TASK_BOX)
    assert record is not None
    assert record.task_type == "box_qa"
    assert result.data["qa"]["id"] == result.qa_id


def test_box_qa_saves_one_record_and_links_it(task_stack):
    result = task_stack.service.run(task_stack.request(question="去除率、平衡吸附量？"))
    stored = task_stack.records.for_box(TASK_BOX)
    assert len(stored) == 1  # task 4.3 saved it; the task layer only linked it
    assert stored[0].id == result.qa_id
    assert stored[0].task_result is not None


# --- mixed requests and records ----------------------------------------------


def test_mixed_request_keeps_each_step_separate_and_linked(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            question="总结这两篇论文的主要发现，然后比较这两篇论文的实验条件",
            paper_ids=[task_stack.names.zh, task_stack.names.pb],
        )
    )
    assert result.task_type == "task_plan"
    assert result.answer_type == "task_plan"
    assert result.status.value in ("partial", "completed")
    assert [step.task_type for step in result.sub_results] == [
        "paper_summary",
        "paper_comparison",
    ]
    assert len({step.qa_id for step in result.sub_results}) == 2
    assert all(step.qa_id and step.status.value != "failed" for step in result.sub_results)
    assert result.answer and "2 个子任务" in result.answer

    parent = task_stack.records.get(result.qa_id, box_id=TASK_BOX)
    assert parent is not None
    assert parent.task_type == "task_plan"
    assert parent.sub_task_ids == [step.qa_id for step in result.sub_results]
    for step in result.sub_results:
        child = task_stack.records.get(step.qa_id, box_id=TASK_BOX)
        assert child is not None and child.parent_qa_id == result.qa_id


def test_every_result_round_trips_through_the_section_ten_envelope(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            task_type="paper_summary",
            question="总结这篇论文",
            paper_ids=[task_stack.names.zh],
        )
    )
    envelope = result.to_envelope()
    json.dumps(envelope, ensure_ascii=False)
    assert envelope["processing_status"] == "completed"
    assert envelope["box_id"] == TASK_BOX
    assert envelope["task_type"] == "paper_summary"
    assert envelope["answer_type"] == "paper_summary"
    assert envelope["data"] and envelope["citations"]
    assert envelope["needs_input"] == []
    record = task_stack.records.get(result.qa_id, box_id=TASK_BOX)
    assert record is not None
    assert record.task_type == "paper_summary"
    assert record.task_result is not None
    assert record.task_result["task_type"] == "paper_summary"


def test_access_denied_box_saves_no_record(task_stack):
    result = task_stack.service.run(
        task_stack.request(
            box_id=TASK_OTHER_BOX,
            user_id=TASK_OTHER_USER + "-stranger",
            task_type="paper_summary",
            question="总结这篇论文",
        )
    )
    assert result.status.value == "failed"
    assert result.error.code == "BOX_ACCESS_DENIED"
    assert result.qa_id is None
    assert task_stack.records.for_box(TASK_OTHER_BOX) == []


def test_a_handler_crash_becomes_a_failed_envelope(task_stack, monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("labbox.tasks.service.run_paper_summary", explode)
    result = task_stack.service.run(
        task_stack.request(
            task_type="paper_summary",
            question="总结这篇论文",
            paper_ids=[task_stack.names.zh],
        )
    )
    assert result.status.value == "failed"
    assert result.error.code == "TASK_HANDLER_FAILED"
    assert result.error.details["reason"] == "RuntimeError"

