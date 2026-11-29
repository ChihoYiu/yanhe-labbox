"""任务 5.5：拟合前确认。

The tests drive the same service entry point the UI uses. They check the gate
itself, not only the slope: a preflight must not call the fit, a confirmation must
be bound to the fingerprint, and changed data must invalidate the old approval.
"""

from __future__ import annotations

import pytest

from labbox.boxscope.context import resolve_box_context
from labbox.tasks import (
    FIT_CONFIRMATION_INCOMPLETE,
    FIT_CONFIRMATION_INVALID,
    FIT_CONFIRMATION_STALE,
    FIT_CONDITION_INCOMPATIBLE,
    FIT_MODEL_UNSUPPORTED,
    FIT_NO_RAW_OBSERVATIONS,
    FIT_SOURCE_IS_SUMMARY,
    FIT_UNIT_UNKNOWN,
    TaskRequest,
)
from labbox.tasks.datasets import read_csv
from labbox.tasks.evidence import EvidenceBroker
from labbox.tasks.fit import run_curve_fit

from conftest import FIT_MAPPINGS, TASK_BOX, TASK_USER


def _preflight(stack, *, mappings=FIT_MAPPINGS, dataset_ids=None, **kwargs):
    request = stack.request(
        question=kwargs.pop("question", "用初始浓度和吸附量做线性拟合"),
        dataset_ids=dataset_ids or [stack.names.dataset],
        variable_mappings=mappings,
        **kwargs,
    )
    return stack.service.run(request)


def _confirmation(preflight, *, analysis_id, **overrides):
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
    confirmation = {
        "confirmed": True,
        "fingerprint": preflight["snapshot"]["fingerprint"],
        "preflight_id": preflight["preflight_id"],
        "box_id": TASK_BOX,
        "user_id": TASK_USER,
        "model": preflight["model"]["name"],
        "confirmed_items": [
            item["id"] for item in preflight.get("confirmations_required") or []
        ],
        "mappings": mappings,
        "conversions": conversions,
        "group_by": (preflight.get("grouping") or {}).get("column_name"),
        "analysis_id": analysis_id,
    }
    confirmation.update(overrides)
    return confirmation


def _confirm(stack, result, **overrides):
    preflight = result.data["fit_preflight"]
    confirmation = _confirmation(
        preflight, analysis_id=result.data["analysis_id"], **overrides
    )
    return stack.service.confirm_fit(
        TASK_BOX,
        result.data["analysis_id"],
        confirmation,
        user_id=TASK_USER,
    )


# --- preflight gate ----------------------------------------------------------


def test_preflight_returns_confirmation_list_and_does_not_call_the_fit(task_stack):
    result = _preflight(task_stack)

    assert result.data["fit_state"] == "awaiting_confirmation"
    assert result.data["fit_executed"] is False
    assert result.data["analysis"]["metrics"] == []
    preflight = result.data["fit_preflight"]
    assert {item["id"] for item in preflight["confirmations_required"]} >= {
        "confirm_mapping",
        "confirm_grouping",
    }
    # The confounder is proposed from the data, not silently pooled.
    assert preflight["fit_mode"] == "grouped_fit"
    assert preflight["grouping"]["column_name"] == "组别"
    assert preflight["comparability_status"] == "needs_confirmation"
    assert preflight["snapshot"]["fingerprint"]


def test_bare_confirmed_true_is_not_authorization(task_stack):
    result = _preflight(task_stack)
    refused = task_stack.service.confirm_fit(
        TASK_BOX, result.data["analysis_id"], {"confirmed": True}, user_id=TASK_USER
    )

    assert refused.status.value == "failed"
    assert refused.error.code == FIT_CONFIRMATION_INVALID
    assert refused.needs_input[0].field == "fit_confirmation"


def test_confirmation_bound_to_the_fingerprint_runs_the_fit(task_stack):
    result = _preflight(task_stack)
    confirmed = _confirm(task_stack, result)

    assert confirmed.error is None
    assert confirmed.status.value in ("completed", "partial")
    analysis = confirmed.data["analysis"]
    assert analysis["fit_state"] == "completed"
    assert analysis["fit_confirmation"]["fingerprint"] == result.data["fit_preflight"][
        "snapshot"
    ]["fingerprint"]
    assert analysis["fit_confirmation"]["confirmation_kind"] == "user"
    slopes = [item for item in analysis["metrics"] if item["name"] == "slope"]
    assert len(slopes) == 2
    assert all(item["group"] in ("对照组", "改性组") for item in slopes)
    stored = task_stack.analyses.get(analysis["id"], TASK_BOX)
    assert stored is not None and stored.fit_state == "completed"
    assert stored.fit_confirmation is not None


def test_changed_data_makes_the_old_confirmation_stale(task_stack):
    result = _preflight(task_stack)
    confirmation = _confirmation(
        result.data["fit_preflight"], analysis_id=result.data["analysis_id"]
    )
    task_stack.table.rows[0]["吸附量(mg/g)"] = "99.9"

    refused = task_stack.service.confirm_fit(
        TASK_BOX, result.data["analysis_id"], confirmation, user_id=TASK_USER
    )

    assert refused.status.value == "failed"
    assert refused.error.code == FIT_CONFIRMATION_STALE
    assert refused.error.details["expected_fingerprint"] != refused.error.details[
        "current_fingerprint"
    ]
    assert refused.data["fit_state"] == "awaiting_confirmation"


def test_paper_reference_does_not_make_a_valid_confirmation_stale(task_stack):
    result = _preflight(
        task_stack,
        paper_ids=[task_stack.names.zh],
    )
    assert result.data["fit_preflight"]["fit_state"] == "awaiting_confirmation"

    confirmed = _confirm(task_stack, result)

    assert confirmed.error is None
    assert confirmed.status.value in ("completed", "partial")
    assert confirmed.data["analysis"]["fit_confirmation"]["fingerprint"] == result.data[
        "fit_preflight"
    ]["snapshot"]["fingerprint"]


def test_confirmation_missing_a_required_item_is_refused(task_stack):
    result = _preflight(task_stack)
    refused = _confirm(
        task_stack,
        result,
        confirmed_items=["confirm_mapping"],  # grouping left out
        group_by=None,
    )

    assert refused.status.value == "failed"
    assert refused.error.code == FIT_CONFIRMATION_INCOMPLETE
    assert "confirm_grouping" in refused.error.details["missing_items"]


def test_confirmation_naming_another_model_is_invalid(task_stack):
    result = _preflight(task_stack)
    refused = _confirm(task_stack, result, model="pseudo_second_order")

    assert refused.status.value == "failed"
    assert refused.error.code == FIT_CONFIRMATION_INVALID


# --- raw observations and blocking ------------------------------------------


def test_a_summary_table_or_paper_parameters_cannot_be_refitted(task_stack):
    summary = read_csv(
        "拟合参数,数值\n速率常数,0.12\n拟合优度R2,0.996\n平衡吸附量,46.2\n",
        box_id=TASK_BOX,
        name="论文汇总参数表",
    )
    task_stack.datasets.add(summary)

    result = _preflight(
        task_stack,
        mappings=[
            {"role": "x", "column_name": "拟合参数"},
            {"role": "y", "column_name": "数值"},
        ],
        dataset_ids=[summary.dataset.id],
        paper_ids=[task_stack.names.zh],
    )

    assert result.status.value == "failed"
    assert result.error.code in (FIT_SOURCE_IS_SUMMARY, FIT_NO_RAW_OBSERVATIONS)
    preflight = result.data["fit_preflight"]
    assert preflight["fit_state"] == "blocked"
    assert result.data["analysis"]["metrics"] == []
    assert preflight["confirmations_required"] == []
    assert any(
        item["code"] == FIT_SOURCE_IS_SUMMARY
        for item in preflight["blocking_reasons"]
    )


def test_paper_without_a_dataset_is_blocked_by_the_handler(task_stack):
    context = resolve_box_context(TASK_BOX, user_id=TASK_USER, registry=task_stack.registry)
    broker = EvidenceBroker(
        context=context, papers=task_stack.papers, datasets=task_stack.datasets
    )
    request = TaskRequest(
        box_id=TASK_BOX,
        question="用论文报告值重新拟合",
        task_type="data_analysis",
        method="curve_fit",
        paper_ids=[task_stack.names.zh],
        user_id=TASK_USER,
    )

    result = run_curve_fit(
        request,
        context=context,
        broker=broker,
        datasets=task_stack.datasets,
        experiments=task_stack.experiments,
        analyses=task_stack.analyses,
        store=task_stack.analyses,
    )

    assert result.status.value == "failed"
    assert result.error.code == FIT_NO_RAW_OBSERVATIONS
    preflight = result.data["fit_preflight"]
    assert preflight["fit_state"] == "blocked"
    assert any(
        item["code"] == FIT_NO_RAW_OBSERVATIONS
        for item in preflight["blocking_reasons"]
    )
    paper_source = next(item for item in preflight["sources"] if item["source_type"] == "paper")
    assert paper_source["raw_observation_count"] == 0
    assert paper_source["reported_parameters"]


def test_missing_units_are_blocked_before_any_fit(task_stack):
    table = read_csv("x,y\n1,2\n2,4\n3,6\n", box_id=TASK_BOX, name="无单位")
    task_stack.datasets.add(table)
    result = _preflight(
        task_stack,
        mappings=[
            {"role": "x", "column_name": "x", "review_status": "confirmed"},
            {"role": "y", "column_name": "y", "review_status": "confirmed"},
        ],
        dataset_ids=[table.dataset.id],
    )

    assert result.status.value == "failed"
    assert result.error.code == FIT_UNIT_UNKNOWN
    assert result.data["analysis"]["metrics"] == []


def test_an_unimplemented_model_is_blocked_not_approximated(task_stack):
    result = _preflight(
        task_stack,
        fit_options={"model": "pseudo_second_order"},
    )

    assert result.status.value == "failed"
    assert result.error.code == FIT_MODEL_UNSUPPORTED
    assert result.data["fit_preflight"]["fit_state"] == "blocked"


def test_cross_source_condition_difference_requires_grouping_or_is_blocked(task_stack):
    left = read_csv(
        "温度(℃),浓度(mg/L),吸附量(mg/g)\n25,1,2\n25,2,4\n25,3,6\n",
        box_id=TASK_BOX,
        name="批一",
    )
    right = read_csv(
        "浓度(mg/L),吸附量(mg/g)\n4,8\n5,10\n6,12\n",
        box_id=TASK_BOX,
        name="批二（未报告温度）",
    )
    task_stack.datasets.add(left)
    task_stack.datasets.add(right)
    mappings = []
    for table in (left, right):
        mappings.extend(
            [
                {
                    "role": "x",
                    "dataset_id": table.dataset.id,
                    "column_name": "浓度(mg/L)",
                    "review_status": "confirmed",
                },
                {
                    "role": "y",
                    "dataset_id": table.dataset.id,
                    "column_name": "吸附量(mg/g)",
                    "review_status": "confirmed",
                },
            ]
        )

    result = _preflight(
        task_stack,
        mappings=mappings,
        dataset_ids=[left.dataset.id, right.dataset.id],
    )

    assert result.status.value == "failed"
    assert result.error.code == FIT_CONDITION_INCOMPATIBLE
    assert result.data["fit_preflight"]["fit_state"] == "blocked"


# --- units, grouping and range ----------------------------------------------


def test_unit_conversion_is_shown_then_applied_only_after_confirmation(task_stack):
    preflight_result = _preflight(
        task_stack, fit_options={"target_units": {"x": "g/L"}}
    )
    preflight = preflight_result.data["fit_preflight"]
    conversion = next(
        item
        for item in preflight["checks"]
        if item["dimension"] == "unit" and item["status"] == "conversion_required"
    )
    assert conversion["conversion"]["formula"]
    assert conversion["conversion"]["from_unit"] == "mg/L"
    assert conversion["conversion"]["to_unit"] == "g/L"

    confirmed = _confirm(task_stack, preflight_result)
    assert confirmed.error is None
    analysis = confirmed.data["analysis"]
    slopes = [item["value"] for item in analysis["metrics"] if item["name"] == "slope"]
    assert slopes == [296.0, 296.0]  # mg/L -> g/L multiplies the slope by 1000
    assert analysis["fit_confirmation"]["conversions"][0]["applied"] is True
    assert analysis["fit_preflight"]["fit_range"]["x_max"] == 0.15


def test_fit_range_outside_the_observations_needs_extrapolation_confirmation(task_stack):
    table = read_csv(
        "浓度(mg/L),吸附量(mg/g)\n1,2\n2,4\n3,6\n4,8\n",
        box_id=TASK_BOX,
        name="标定",
    )
    task_stack.datasets.add(table)
    mappings = [
        {"role": "x", "column_name": "浓度(mg/L)", "review_status": "confirmed"},
        {"role": "y", "column_name": "吸附量(mg/g)", "review_status": "confirmed"},
    ]
    preflight_result = _preflight(
        task_stack,
        mappings=mappings,
        dataset_ids=[table.dataset.id],
        fit_options={"fit_range": {"x_min": 0, "x_max": 10}},
    )
    preflight = preflight_result.data["fit_preflight"]
    assert preflight["fit_state"] == "awaiting_confirmation"
    assert any(
        item["id"] == "confirm_fit_range"
        for item in preflight["confirmations_required"]
    )
    assert preflight["fit_range"]["extrapolation"] is True

    confirmed = _confirm(
        task_stack,
        preflight_result,
        fit_range={"x_min": 0, "x_max": 10},
    )
    assert confirmed.error is None
    assert any(
        "外推" in item
        for item in confirmed.data["analysis"]["limitations"]
    )


def test_time_can_be_the_x_variable_while_other_conditions_stay_fixed(task_stack):
    table = read_csv(
        "时间(min),温度(℃),吸附量(mg/g)\n0,25,0\n10,25,5\n20,25,9\n30,25,12\n",
        box_id=TASK_BOX,
        name="动力学",
    )
    task_stack.datasets.add(table)
    result = _preflight(
        task_stack,
        mappings=[
            {"role": "x", "column_name": "时间(min)", "review_status": "confirmed"},
            {"role": "y", "column_name": "吸附量(mg/g)", "review_status": "confirmed"},
        ],
        dataset_ids=[table.dataset.id],
    )

    # Time varies on purpose: it is the fit variable, not a confounding condition.
    preflight = result.data["fit_preflight"]
    assert result.data["fit_state"] == "completed"
    assert preflight["fit_mode"] == "single_source"
    assert all(
        not (
            check["dimension"] == "experimental_conditions"
            and check["item"] == "contact_time"
            and check["status"] != "match"
        )
        for check in preflight["checks"]
    )
    assert result.data["analysis"]["metrics"]


def test_dataset_from_another_box_is_never_read(task_stack):
    result = _preflight(
        task_stack,
        dataset_ids=[task_stack.names.foreign_dataset],
    )

    assert result.status.value == "failed"
    assert result.error.code == "TASK_DATASET_NOT_IN_BOX"
    assert "fit_preflight" not in result.data
    assert result.data.get("analysis", {}).get("metrics") in (None, [])
