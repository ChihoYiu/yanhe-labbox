"""Deterministic statistics for the ``data_analysis`` task (task 4.5).

Every number a data-analysis answer reports comes out of this module. The task brief's
rule — never let a language model produce the statistics — is only enforceable if the
numbers have a source that is not a model, so the descriptive summary, the Welch
two-sample comparison and the ordinary-least-squares fit are all implemented here in
plain arithmetic, with the t-distribution tail computed from the regularised incomplete
beta function rather than approximated.

These are the smallest tests and fits that answer what a student asks of one CSV:
"how big is the difference between these groups, is it more than noise, and is this
curve linear". Anything requiring more (replicate weighting, multi-model selection,
non-linear kinetics) is reported as out of scope instead of faked.
"""

from __future__ import annotations

import math
import statistics as stats
from typing import Sequence

MIN_POINTS_PER_GROUP = 2
MIN_POINTS_FOR_FIT = 3

# Two-sided p-value thresholds the UI labels as significance bands.
SIGNIFICANCE_LEVELS = (0.05, 0.01)


def describe(values: Sequence[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0, "mean": None, "sd": None, "min": None, "max": None, "median": None}
    return {
        "n": len(values),
        "mean": _round(stats.fmean(values)),
        "sd": _round(stats.stdev(values)) if len(values) > 1 else None,
        "min": _round(min(values)),
        "max": _round(max(values)),
        "median": _round(stats.median(values)),
    }


def welch_compare(left: Sequence[float], right: Sequence[float]) -> dict[str, object]:
    """Welch's two-sample t-test: equal variances are not assumed.

    Two groups measured under different conditions or in different units are not the
    same quantity, so the caller has to prove comparability before asking for this;
    the function itself only refuses sample sizes too small to say anything.
    """

    if len(left) < MIN_POINTS_PER_GROUP or len(right) < MIN_POINTS_PER_GROUP:
        raise ValueError(
            f"每组至少需要 {MIN_POINTS_PER_GROUP} 个数值才能比较（当前 "
            f"{len(left)} 与 {len(right)}）"
        )
    mean_a, mean_b = stats.fmean(left), stats.fmean(right)
    var_a = stats.variance(left) if len(left) > 1 else 0.0
    var_b = stats.variance(right) if len(right) > 1 else 0.0
    se_a, se_b = var_a / len(left), var_b / len(right)
    standard_error = math.sqrt(se_a + se_b)
    difference = mean_a - mean_b
    if standard_error == 0:
        return {
            "method": "welch_t_test",
            "n_left": len(left),
            "n_right": len(right),
            "mean_left": _round(mean_a),
            "mean_right": _round(mean_b),
            "difference": _round(difference),
            "standard_error": 0.0,
            "t_statistic": None,
            "degrees_of_freedom": None,
            "p_value": None,
            "note": "两组数据各自没有波动（标准差为 0），无法计算 t 统计量",
        }
    t_statistic = difference / standard_error
    # Welch–Satterthwaite. A group with one point, or with zero variance, contributes
    # no term; the clamp keeps the degrees of freedom inside the pooled range.
    term_a = se_a**2 / (len(left) - 1) if len(left) > 1 else 0.0
    term_b = se_b**2 / (len(right) - 1) if len(right) > 1 else 0.0
    denom = term_a + term_b
    dof = (se_a + se_b) ** 2 / denom if denom > 0 else 1.0
    dof = min(max(dof, 1.0), float(len(left) + len(right) - 2))
    p_value = two_sided_p_from_t(t_statistic, dof)
    return {
        "method": "welch_t_test",
        "n_left": len(left),
        "n_right": len(right),
        "mean_left": _round(mean_a),
        "mean_right": _round(mean_b),
        "difference": _round(difference),
        "relative_difference": _round(difference / mean_b) if mean_b else None,
        "standard_error": _round(standard_error),
        "t_statistic": _round(t_statistic),
        "degrees_of_freedom": _round(dof),
        "p_value": None if p_value is None else round(p_value, 6),
    }


def two_sided_p_from_t(t_statistic: float, dof: float) -> float | None:
    """P(|T| >= |t|) for a Student t with ``dof`` degrees of freedom."""

    if dof <= 0 or not math.isfinite(t_statistic):
        return None
    x = dof / (dof + t_statistic * t_statistic)
    return _regularized_incomplete_beta(dof / 2.0, 0.5, x)


def linear_fit(xs: Sequence[float], ys: Sequence[float]) -> dict[str, object]:
    """Ordinary least squares ``y = slope * x + intercept``, with its R² and residuals.

    Only paired finite points are used, and the caller must have decided the two
    columns are the same quantity in compatible units before trusting the slope.
    """

    pairs = [
        (float(x), float(y))
        for x, y in zip(xs, ys)
        if x is not None and y is not None and math.isfinite(x) and math.isfinite(y)
    ]
    if len(pairs) < MIN_POINTS_FOR_FIT:
        raise ValueError(f"线性拟合至少需要 {MIN_POINTS_FOR_FIT} 组数据点（当前 {len(pairs)}）")
    n = len(pairs)
    mean_x = stats.fmean(pair[0] for pair in pairs)
    mean_y = stats.fmean(pair[1] for pair in pairs)
    sxx = sum((x - mean_x) ** 2 for x, _ in pairs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    if sxx == 0:
        raise ValueError("自变量全部相同，无法拟合斜率")
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    residuals = [y - (slope * x + intercept) for x, y in pairs]
    sse = sum(item * item for item in residuals)
    sst = sum((y - mean_y) ** 2 for _, y in pairs)
    r_squared = 1.0 - sse / sst if sst else None
    degrees_of_freedom = n - 2
    residual_sd = math.sqrt(sse / degrees_of_freedom) if degrees_of_freedom > 0 else None
    standard_error_slope = (
        math.sqrt((sse / degrees_of_freedom) / sxx) if degrees_of_freedom > 0 and sxx else None
    )
    return {
        "model": "y = slope * x + intercept",
        "n": n,
        "slope": _round(slope),
        "intercept": _round(intercept),
        "r_squared": None if r_squared is None else _round(r_squared),
        "pearson_r": _round(_pearson_r(pairs, mean_x, mean_y)),
        "residual_sd": None if residual_sd is None else _round(residual_sd),
        "standard_error_slope": None
        if standard_error_slope is None
        else _round(standard_error_slope),
        "x_min": _round(min(pair[0] for pair in pairs)),
        "x_max": _round(max(pair[0] for pair in pairs)),
        "fitted_points": [[_round(x), _round(y)] for x, y in pairs],
    }


def group_values(
    rows: Sequence[dict[str, str]], *, group_column: str, value_column: str
) -> dict[str, list[float]]:
    """Bucket one numeric column by the labels of another, keeping file order."""

    grouped: dict[str, list[float]] = {}
    for row in rows:
        label = str(row.get(group_column, "")).strip()
        cell = str(row.get(value_column, "")).strip()
        if not label or not cell:
            continue
        try:
            value = float(cell.replace(" ", "").replace(",", ""))
        except ValueError:
            continue
        grouped.setdefault(label, []).append(value)
    return grouped


def _pearson_r(pairs: list[tuple[float, float]], mean_x: float, mean_y: float) -> float | None:
    sxx = sum((x - mean_x) ** 2 for x, _ in pairs)
    syy = sum((y - mean_y) ** 2 for _, y in pairs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def _regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    """I_x(a, b) — the continued-fraction evaluation from Numerical Recipes."""

    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_prefix = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    prefix = math.exp(ln_prefix)
    if x < (a + 1.0) / (a + b + 2.0):
        return prefix * _betacf(a, b, x) / a
    return 1.0 - prefix * _betacf(b, a, 1.0 - x) / b


def _betacf(a: float, b: float, x: float, iterations: int = 300, epsilon: float = 3e-12) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    total = d
    for step in range(1, iterations + 1):
        m2 = 2 * step
        aa = step * (b - step) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        total *= d * c
        aa = -(a + step) * (qab + step) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        total *= delta
        if abs(delta - 1.0) < epsilon:
            break
    return total


def _round(value: float) -> float:
    return round(float(value), 6)
