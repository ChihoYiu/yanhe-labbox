"""任务 4.5 统计与拟合：数值来自代码，不来自语言模型。

Known reference values (Student-t table, exact line) keep the tests independent of
whatever the demo dataset happens to contain: if these drift, the numbers in a task
result are no longer trustworthy.
"""

from __future__ import annotations

import pytest

from labbox.tasks.statistics import (
    MIN_POINTS_FOR_FIT,
    MIN_POINTS_PER_GROUP,
    describe,
    group_values,
    linear_fit,
    two_sided_p_from_t,
    welch_compare,
)


def test_describe_reports_sample_statistics():
    stats = describe([1.0, 2.0, 3.0, 4.0])
    assert stats["n"] == 4
    assert stats["mean"] == 2.5
    assert stats["median"] == 2.5
    assert stats["min"] == 1.0 and stats["max"] == 4.0
    assert stats["sd"] == pytest.approx(1.290994, abs=1e-6)


def test_describe_on_empty_is_all_none_not_zero():
    stats = describe([])
    assert stats == {"n": 0, "mean": None, "sd": None, "min": None, "max": None, "median": None}


def test_p_value_matches_the_t_table_at_the_five_percent_cutoff():
    # t(0.975, 10) = 2.228 → two-sided p = 0.05.
    assert two_sided_p_from_t(2.228, 10) == pytest.approx(0.05, abs=5e-4)
    assert two_sided_p_from_t(0.0, 10) == pytest.approx(1.0, abs=1e-9)
    assert two_sided_p_from_t(1.812, 10) == pytest.approx(0.10, abs=1e-2)


def test_welch_test_is_symmetric_and_reports_its_terms():
    left = [30.2, 45.1, 59.8]
    right = [50.3, 65.4, 79.9]
    forward = welch_compare(left, right)
    backward = welch_compare(right, left)
    assert forward["method"] == "welch_t_test"
    assert forward["n_left"] == 3 and forward["n_right"] == 3
    assert forward["t_statistic"] == pytest.approx(-backward["t_statistic"])
    assert forward["p_value"] == pytest.approx(backward["p_value"])
    assert 0.0 <= forward["p_value"] <= 1.0
    assert 1.0 <= forward["degrees_of_freedom"] <= 4.0  # Welch–Satterthwaite range
    assert forward["difference"] == pytest.approx(-20.166667, abs=1e-6)


def test_welch_test_refuses_a_group_too_small_to_say_anything():
    with pytest.raises(ValueError):
        welch_compare([1.0], [2.0, 3.0])
    assert MIN_POINTS_PER_GROUP == 2


def test_welch_flags_identical_groups_as_uncomputable_not_significant():
    outcome = welch_compare([5.0, 5.0], [5.0, 5.0])
    assert outcome["t_statistic"] is None
    assert outcome["p_value"] is None
    assert "无法计算" in outcome["note"]


def test_linear_fit_recovers_the_exact_line():
    xs = [0.0, 1.0, 2.0, 3.0, 4.0]
    ys = [2.0 * x + 1.0 for x in xs]
    fit = linear_fit(xs, ys)
    assert fit["n"] == len(xs)
    assert fit["slope"] == pytest.approx(2.0, abs=1e-6)
    assert fit["intercept"] == pytest.approx(1.0, abs=1e-6)
    assert fit["r_squared"] == pytest.approx(1.0, abs=1e-9)
    assert fit["residual_sd"] == pytest.approx(0.0, abs=1e-9)
    assert fit["pearson_r"] == pytest.approx(1.0, abs=1e-9)


def test_linear_fit_needs_enough_points_and_variation():
    with pytest.raises(ValueError):
        linear_fit([1.0, 2.0], [1.0, 2.0])
    assert MIN_POINTS_FOR_FIT == 3
    with pytest.raises(ValueError):
        linear_fit([1.0, 1.0, 1.0], [1.0, 2.0, 3.0])


def test_group_values_keeps_file_order_and_skips_blanks():
    rows = [
        {"组": "乙", "值": "2.5"},
        {"组": "甲", "值": "1.0"},
        {"组": "乙", "值": ""},
        {"组": "甲", "值": "3.0"},
        {"组": "乙", "值": "4.5"},
    ]
    grouped = group_values(rows, group_column="组", value_column="值")
    assert grouped == {"乙": [2.5, 4.5], "甲": [1.0, 3.0]}
