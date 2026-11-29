"""Fact and unit rules: what may be normalised, and what must stay 待核对.

These are the contract rules of task 3.6 checked one expression at a time,
before any grouping logic is involved.
"""

from __future__ import annotations

import pytest

from labbox.extraction.values import (
    KIND_AMBIGUOUS,
    KIND_APPROX,
    KIND_BOUND,
    KIND_EXACT,
    KIND_NON_NUMERIC,
    KIND_RANGE,
    KIND_UNCERTAIN,
    canonical_unit,
    parse_quantity,
    unit_of,
)


@pytest.mark.parametrize(
    "raw, number, unit",
    [
        ("25 degrees Celsius", 25, "°C"),
        ("800 摄氏度", 800, "°C"),
        ("45 min", 45, "min"),
        ("2 h", 2, "h"),
        ("46.2 mg/g", 46.2, "mg/g"),
        ("0.5 g", 0.5, "g"),
        ("100 rpm", 100, "rpm"),
        ("0.1 mol/L", 0.1, "mol/L"),
        ("92%", 92, "%"),
        ("92 percent", 92, "%"),
        ("1,200 mg/L", 1200, "mg/L"),
    ],
)
def test_exact_readings_normalise_value_and_unit_spelling(raw, number, unit):
    quantity = parse_quantity(raw)
    assert quantity.kind == KIND_EXACT
    assert quantity.number == number
    assert quantity.normalized_unit == unit
    assert not quantity.needs_review


def test_normalisation_never_converts_a_quantity():
    """Only spellings are canonicalised: no unit system is imposed on the paper."""

    assert parse_quantity("0.1 L").number == 0.1
    assert parse_quantity("0.1 L").normalized_unit == "L"
    assert parse_quantity("25 degrees Celsius").number == 25
    assert parse_quantity("25 degrees Celsius").normalized_unit == "°C"
    # Not 298.15 K, and "0.1 L" is never rewritten as "100 mL".
    assert parse_quantity("0.1 L").raw == "0.1 L"


@pytest.mark.parametrize(
    "raw",
    [
        "from 5 to 100 mg/L",
        "5 至 100 mg/L",
        "介于 5 与 100 mg/L",
        "范围为 5 到 100 mg/L",
    ],
)
def test_ranges_keep_the_wording_and_ask_for_review(raw):
    quantity = parse_quantity(raw)
    assert quantity.kind == KIND_RANGE
    assert quantity.number is None
    assert quantity.normalized_unit is None
    assert quantity.needs_review


@pytest.mark.parametrize(
    "raw",
    [
        "about 12.5 mg/g",
        "approximately 12.5 mg/g",
        "约 12.5 mg/g",
        "约为 12.5 mg/g",
        "~12.5 mg/g",
        "12.5 mg/g 左右",
    ],
)
def test_approximations_are_not_filed_as_exact_numbers(raw):
    quantity = parse_quantity(raw)
    assert quantity.kind == KIND_APPROX
    assert quantity.number is None
    assert quantity.needs_review


@pytest.mark.parametrize(
    "raw",
    ["above 0.999", "低于 0.05", "within 120 min", "no more than 5 mg/L", "> 0.99"],
)
def test_inequality_bounds_stay_bounds(raw):
    quantity = parse_quantity(raw)
    assert quantity.kind == KIND_BOUND
    assert quantity.number is None
    assert quantity.needs_review


def test_uncertainty_keeps_both_numbers_in_the_quote():
    quantity = parse_quantity("± 5 percent")
    assert quantity.kind == KIND_UNCERTAIN
    assert quantity.number is None
    assert quantity.needs_review


def test_decimal_or_thousands_is_not_resolved_from_a_fragment():
    """1.200 is either 1.2 with three decimals or a thousands group."""

    quantity = parse_quantity("1.200 mg/g")
    assert quantity.kind == KIND_AMBIGUOUS
    assert quantity.number is None
    assert "1.200" in quantity.reason
    assert quantity.needs_review

    # 0.999 cannot be a thousands group, so it stays a plain reading.
    assert parse_quantity("0.999").number == 0.999


def test_unknown_unit_is_quoted_but_not_normalised():
    quantity = parse_quantity("0.1 M")
    assert quantity.unit_raw == "M"
    assert quantity.normalized_unit is None
    assert quantity.number is None
    assert quantity.needs_review


def test_qualitative_wording_has_no_number_to_invent():
    quantity = parse_quantity("decreased as the initial concentration increased")
    assert quantity.kind == KIND_NON_NUMERIC
    assert quantity.number is None
    assert not quantity.needs_review


def test_two_numbers_without_a_range_marker_are_not_picked_apart():
    quantity = parse_quantity("0.5 g in 0.1 L")
    assert quantity.kind == KIND_AMBIGUOUS
    assert quantity.number is None
    assert quantity.needs_review


def test_scientific_notation_is_left_as_written():
    quantity = parse_quantity("1.2 × 10^-5 mol/L")
    assert quantity.kind == KIND_AMBIGUOUS
    assert quantity.number is None


@pytest.mark.parametrize(
    "spelling, expected",
    [
        ("degrees Celsius", "°C"),
        ("摄氏度", "°C"),
        ("mg per g", "mg/g"),
        ("毫克/升", "mg/L"),
        ("r/min", "rpm"),
        ("minutes", "min"),
        ("percent", "%"),
        ("1.21 gigawatt", None),
    ],
)
def test_unit_spelling_table(spelling, expected):
    assert canonical_unit(spelling) == expected


def test_unit_of_reports_only_an_unambiguous_unit():
    assert unit_of("heated at 800 degrees Celsius") == "°C"
    assert unit_of("0.5 g in 100 mL") is None
    assert unit_of("no unit here") is None
