"""Reading numbers, ranges and units out of paper wording (task 3.6).

The rule this module exists to enforce is the fact/unit rule of the task brief:
`raw_value` always keeps the paper's own expression, and a `normalized_value` is
only produced when the paper states one unambiguous number with a unit we can
name. Nothing here does arithmetic conversion: 0.1 L is never rewritten as
100 mL and 25 degrees Celsius never becomes 298.15 K, because the paper did not
choose a target unit system for us. Canonicalising a *spelling*
(``degrees Celsius`` -> ``°C``) is safe; converting a *quantity* is not.

Every non-exact report (range, approximation, inequality bound, ± uncertainty,
thousands-separator ambiguity, unit not in the table) comes back asking for
review, which is what keeps ``needs_review`` meaningful instead of optimistic.

The ``*_TEXT`` constants are also the building blocks of the extraction rules in
rules.py, so rule matching and value classification can never disagree.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..parsing.models import ReviewStatus

# Kind labels for one reported value. Only EXACT may carry a normalised number.
KIND_NON_NUMERIC = "non_numeric"
KIND_EXACT = "exact"
KIND_RANGE = "range"
KIND_APPROX = "approx"
KIND_BOUND = "bound"
KIND_UNCERTAIN = "uncertain"
KIND_AMBIGUOUS = "ambiguous"

REVIEW_KINDS = frozenset(
    {KIND_RANGE, KIND_APPROX, KIND_BOUND, KIND_UNCERTAIN, KIND_AMBIGUOUS}
)

# --- regex fragments (shared with rules.py) --------------------------------
NUM_TEXT = r"\d+(?:[.,]\d+)?"
APPROX_TEXT = (
    r"(?:about|approximately|approx|ca|around|roughly|near|[~≈]|约|大约|近似|左右|上下)"
)
BOUND_TEXT = (
    r"(?:above|below|over|under|more than|less than|at least|not more than|no more than"
    r"|not less than|up to|within|beyond|greater than|higher than|lower than|as high as"
    r"|as low as|[<>≤≥]|>=|<=|高于|低于|大于|小于|不超过|不少于|至少|以内|以上|以下|高达|超过)"
)
# Copula / reporting words that sit between a field name and its value. They are
# kept inside `raw_value` so the qualifier ("约为 12.5 mg/g") survives.
HEAD_TEXT = (
    r"(?:约\s*为|大约\s*为|约|大约|近似|介于|范围\s*(?:为|是)?|分别\s*(?:为|达到)|达到|可\s*达"
    r"|可\s*以\s*达|为|是|=|:|：|about|approximately|around|roughly|up to|as high as"
    r"|reached|reach|recorded|measured|of|at|to|was|were|is|are|with)"
)
RANGE_CONN_TEXT = r"(?:to|[-–—~～]|到|至|与|和|and)"
_UNIT_SPELLINGS_ORDERED: tuple[str, ...]

# canonical unit -> spellings written in papers. Spelling normalisation only:
# the magnitude never changes, so `unit` (原文单位) and `normalized_unit` may
# differ in form but never in size.
_UNIT_SPELLINGS: dict[str, tuple[str, ...]] = {
    "°C": (
        "degrees celsius", "degree celsius", "degrees centigrade", "celsius",
        "deg c", "degc", "°c", "℃", "ºc", "摄氏度",
    ),
    "min": ("minutes", "minute", "mins", "min", "分钟"),
    "h": ("hours", "hour", "hrs", "hr", "h", "小时"),
    "d": ("days", "day", "天"),
    "s": ("seconds", "second", "secs", "sec", "秒"),
    "g": ("grams", "gram", "g", "克"),
    "kg": ("kilograms", "kilogram", "kg", "千克", "公斤"),
    "mg": ("milligrams", "milligram", "mg", "毫克"),
    "mL": ("millilitres", "milliliters", "millilitre", "milliliter", "ml", "毫升"),
    "L": ("litres", "liters", "litre", "liter", "l", "升"),
    "mg/g": ("mg/g", "mg per g", "mg g-1", "mg·g−1", "mg·g-1", "毫克/克", "毫克每克"),
    "mg/L": ("mg/l", "mg per l", "mg l-1", "mg·L−1", "毫克/升", "毫克每升"),
    "g/L": ("g/l", "g per l", "g l-1", "克/升", "克每升"),
    "mol/L": ("mol/l", "mol per l", "mol l-1", "molar", "摩尔/升", "摩尔每升"),
    "%": ("percent", "percentage", "%", "％", "百分比", "百分之"),
    "rpm": ("rpm", "r/min", "rev/min", "revolutions per minute", "转每分钟", "转每分"),
    "mesh": ("mesh", "目"),
    "m²/g": ("m2/g", "m²/g", "m^2/g", "平方米每克", "平方米/克"),
    "kPa": ("kpa", "kilopascal", "千帕"),
    "atm": ("atm", "atmosphere", "大气压"),
}

_UNIT_LOOKUP = {
    spelling.lower(): canonical
    for canonical, spellings in _UNIT_SPELLINGS.items()
    for spelling in spellings
}
# Longest spellings first, so "mg/g" wins over "mg" and "minutes" over "min".
_ALL_SPELLINGS = tuple(sorted(_UNIT_LOOKUP, key=len, reverse=True))
_ASCII_SPELLINGS = [
    s for s in _ALL_SPELLINGS if re.fullmatch(r"[a-z0-9%/·\-.\s^²]+", s)
]
_CJK_SPELLINGS = [s for s in _ALL_SPELLINGS if s not in _ASCII_SPELLINGS]
UNIT_TEXT = (
    "(?:"
    + "|".join(re.escape(s) for s in _ASCII_SPELLINGS)
    + ")(?![0-9a-zµ%²])|(?:"
    + "|".join(re.escape(s) for s in _CJK_SPELLINGS)
    + ")"
)

RANGE_HEAD_TEXT = r"(?:from|between|介于|范围\s*(?:为|是)?|达到)"
UNCERTAIN_TEXT = rf"(?:±|\+-|/\-)\s*{NUM_TEXT}"
# One reported value, exactly as written: qualifier + number(s) + unit.
VALUE_TEXT = (
    rf"(?:{HEAD_TEXT}\s*)?(?:{APPROX_TEXT}\s*)?(?:{BOUND_TEXT}\s*)?"
    rf"(?:{RANGE_HEAD_TEXT}\s*)?(?:±|\+-|/\-)?\s*{NUM_TEXT}"
    rf"(?:\s*(?:±|\+-|/\-)\s*{NUM_TEXT})?"
    rf"(?:\s*(?:{RANGE_CONN_TEXT})\s*{NUM_TEXT})?"
    rf"(?:\s*(?:{UNIT_TEXT}))?"
    rf"(?:\s*(?:{APPROX_TEXT}))?"
)
# A phrase value with no number: material, method, model or variable name.
PHRASE_TEXT = r"[A-Za-zµ][A-Za-z0-9µ\-/\.]{1,40}(?:\s+[A-Za-zµ][A-Za-z0-9µ\-/\.]{1,40}){0,4}"
CJK_PHRASE_TEXT = r"[\u4e00-\u9fff][\u4e00-\u9fff0-9µ\-\./]{0,14}"

_NUM_RE = re.compile(NUM_TEXT)
CJK_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
_APPROX_RE = re.compile(APPROX_TEXT, re.IGNORECASE)
_BOUND_RE = re.compile(BOUND_TEXT, re.IGNORECASE)
_RANGE_CONN_RE = re.compile(RANGE_CONN_TEXT, re.IGNORECASE)
_UNCERTAIN_RE = re.compile(UNCERTAIN_TEXT, re.IGNORECASE)
# 1.200 / 12.345: a dot plus exactly three digits is either a decimal with three
# significant figures or a thousands group. Unresolvable from a fragment alone,
# so it is never normalised.
_GROUPING_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")
_EXPONENT_RE = re.compile(r"(?:[x×*]\s*10\s*[\^⁻\-]|10\s*[\^⁻]|\d\s*[eE]\s*[+\-−]\s*\d)")
_SEPARATOR_RE = re.compile(r"[,，、;；/]|\s+and\s+|\s+or\s+|\s*与\s*|\s*或\s*")
_UNIT_ANCHOR = re.compile(
    r"\s*(?:" + "|".join(re.escape(s) for s in _ASCII_SPELLINGS) + r")(?![0-9a-zµ%²])",
    re.IGNORECASE,
)
_UNIT_ANCHOR_CJK = re.compile(
    r"\s*(?:" + "|".join(re.escape(s) for s in _CJK_SPELLINGS) + ")", re.IGNORECASE
)
# Anything that still looks like a unit word but is not in the table: kept
# verbatim and flagged, never silently dropped.
_UNKNOWN_UNIT_RE = re.compile(r"\s*([A-Za-zµΩ%°℃/·\-\u4e00-\u9fff]{1,10})")
# Known units only, for `unit_of`.
_ALL_UNITS_RE = re.compile(rf"(?:{UNIT_TEXT})", re.IGNORECASE)

_STOPWORDS = frozenset(
    {
        "of", "in", "at", "the", "a", "an", "for", "to", "and", "or", "per", "with",
        "was", "were", "is", "are", "by", "on", "under", "from", "as", "that", "this",
        "which", "each", "after", "before", "than", "then", "when", "while", "used",
        "solution", "sample", "samples", "test", "tests", "experiment", "experiments",
    }
)


@dataclass(frozen=True)
class Quantity:
    """One value as the paper wrote it, plus what may safely be normalised."""

    raw: str
    kind: str
    number: float | int | None
    numbers: tuple[float | int | None, ...]
    unit_raw: str | None
    normalized_unit: str | None
    review_status: str
    reason: str | None = None

    @property
    def needs_review(self) -> bool:
        return self.review_status == ReviewStatus.NEEDS_REVIEW.value

    @property
    def normalizable(self) -> bool:
        return self.kind == KIND_EXACT and self.number is not None

    def describe(self) -> str:
        """Short label used inside user-facing `warnings` text."""
        return {
            KIND_NON_NUMERIC: "定性表述",
            KIND_EXACT: "确定数值",
            KIND_RANGE: "区间值",
            KIND_APPROX: "近似值",
            KIND_BOUND: "上下限表述",
            KIND_UNCERTAIN: "带误差范围",
            KIND_AMBIGUOUS: "写法有歧义",
        }.get(self.kind, self.kind)


def normalize_space(text: str) -> str:
    return re.sub(r"[ \t\r\n\f\v]+", " ", text or "").strip()


def parse_quantity(raw: str) -> Quantity:
    """Classify one reported value and decide what may be normalised."""

    text = normalize_space(raw)
    if not text:
        return _empty(text, KIND_NON_NUMERIC, None)

    tokens = _NUM_RE.findall(text)
    if not tokens:
        return _empty(text, KIND_NON_NUMERIC, None)

    numbers = tuple(_to_number(token) for token in tokens)
    unit_raw, canonical = _read_unit(text, tokens)
    reason = _ambiguity_reason(text, tokens, numbers)

    if reason is not None:
        kind = KIND_AMBIGUOUS
    elif _UNCERTAIN_RE.search(text):
        kind = KIND_UNCERTAIN
    elif len(tokens) >= 2:
        kind = KIND_RANGE if _RANGE_CONN_RE.search(text) else KIND_AMBIGUOUS
    elif _BOUND_RE.search(text):
        kind = KIND_BOUND
    elif _APPROX_RE.search(text):
        kind = KIND_APPROX
    else:
        kind = KIND_EXACT

    if kind == KIND_EXACT and unit_raw is not None and canonical is None:
        # A number we cannot put on a scale: is "0.1 M" molarity? Keep raw, ask.
        kind = KIND_AMBIGUOUS
        reason = f"未能识别单位「{unit_raw}」，不做标准化"

    if kind == KIND_RANGE and len(numbers) >= 2 and numbers[0] == numbers[1]:
        kind, reason = KIND_EXACT, None

    needs_review = kind in REVIEW_KINDS or reason is not None
    number = numbers[0] if (kind == KIND_EXACT and reason is None) else None

    return Quantity(
        raw=text,
        kind=kind,
        number=number,
        numbers=numbers,
        unit_raw=unit_raw,
        normalized_unit=canonical if number is not None else None,
        review_status=(
            ReviewStatus.NEEDS_REVIEW.value
            if needs_review
            else ReviewStatus.PENDING.value
        ),
        reason=reason,
    )


def canonical_unit(spelling: str | None) -> str | None:
    if not spelling:
        return None
    return _UNIT_LOOKUP.get(normalize_space(spelling).lower())


def unit_of(text: str) -> str | None:
    """Canonical unit named by `text`, when the text names exactly one."""

    found = {canonical_unit(m.group(0)) for m in _ALL_UNITS_RE.finditer(normalize_space(text))}
    found.discard(None)
    return next(iter(found)) if len(found) == 1 else None


def format_number(value: float | int) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def value_group(name: str = "value") -> str:
    """Named capture group holding one reported value (numbers + units)."""
    return rf"(?P<{name}>{VALUE_TEXT})"


def phrase_group(name: str = "value") -> str:
    """Named capture group holding a number-free expression, verbatim."""
    return rf"(?P<{name}>{PHRASE_TEXT}|{CJK_PHRASE_TEXT})"


def _empty(text: str, kind: str, reason: str | None) -> Quantity:
    return Quantity(
        raw=text,
        kind=kind,
        number=None,
        numbers=(),
        unit_raw=None,
        normalized_unit=None,
        review_status=ReviewStatus.PENDING.value,
        reason=reason,
    )


def _to_number(token: str) -> float | int | None:
    """Value of one numeric token, or None when its separators are ambiguous."""

    cleaned = token.strip()
    if _GROUPING_RE.match(cleaned) and not cleaned.startswith("0."):
        return None
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", cleaned):
        value: float = float(cleaned.replace(",", ""))
    else:
        try:
            value = float(cleaned)
        except ValueError:
            return None
    return int(value) if value.is_integer() else value


def _ambiguity_reason(
    text: str, tokens: list[str], numbers: tuple[float | int | None, ...]
) -> str | None:
    if _EXPONENT_RE.search(text):
        return "数值使用科学计数或幂次写法，未做换算"
    grouping = [t for t in tokens if _GROUPING_RE.match(t) and not t.startswith("0.")]
    if grouping:
        return f"「{grouping[0]}」的小数点与千分位写法无法确定，不做标准化"
    if any(value is None for value in numbers):
        return "数值写法无法确定为单一读数"
    if len(tokens) >= 2 and not _RANGE_CONN_RE.search(text):
        return "同一表述中出现多个数值，未判定论文指的是哪一个"
    if len(tokens) >= 3:
        return "表述中列出多个数值，保留原文表达待人工核对"
    return None


def _read_unit(text: str, tokens: list[str]) -> tuple[str | None, str | None]:
    """Unit named after the last number, so "from 5 to 100 mg/L" reads mg/L."""

    last = tokens[-1]
    position = text.rfind(last)
    if position < 0:
        return None, None
    tail = text[position + len(last) :]

    for pattern in (_UNIT_ANCHOR, _UNIT_ANCHOR_CJK):
        match = pattern.match(tail)
        if match:
            spelling = match.group(0).strip()
            return spelling, canonical_unit(spelling)

    match = _UNKNOWN_UNIT_RE.match(tail)
    if match and not _looks_like_prose(match.group(1)):
        return match.group(1), None
    return None, None


_HEAD_WORDS = frozenset(
    {
        "约", "大约", "约为", "大约为", "近似", "介于", "范围", "达到", "可达", "为", "是",
        "=", ":", "：", "about", "approximately", "around", "roughly", "up", "as", "high",
        "reached", "reach", "recorded", "measured", "of", "at", "to", "was", "were", "is",
        "are", "with", "than", "not", "no", "least", "most", "and", "or",
    }
)


def _looks_like_prose(token: str) -> bool:
    """Guard against reading ordinary wording ("of the solution") as a unit."""

    lowered = normalize_space(token).lower()
    return (
        " " in lowered
        or lowered in _STOPWORDS
        or lowered in _HEAD_WORDS
        or all(part in _STOPWORDS or part in _HEAD_WORDS for part in lowered.split())
    )
