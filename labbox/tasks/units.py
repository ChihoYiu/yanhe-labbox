"""Controlled unit arithmetic for the comparability check (task 5.4).

Task 3.6 deliberately refuses to convert quantities: ``0.1 L`` stays ``0.1 L`` and
``25 °C`` never becomes ``298.15 K`` because the paper did not choose a target unit
system. This module is the one place where a *confirmed* conversion may happen, and
it only knows a short, explicit table of rules. Anything outside the table is
reported as unconfirmed rather than guessed.

The table is deliberately pairwise per family, not a dimensional-analysis engine:

* mass (g), volume (L), time (s), length (m), pressure (kPa),
* mass concentration (mg/L), molar concentration (mol/L),
* temperature (°C ↔ K, affine), percent (%) and mass ratio (mg/g),
* rpm (a count per minute, only spelling-normalised).

Molar concentration and mass concentration are *different families*: converting
``mol/L`` to ``mg/L`` needs a molar mass that the paper may not report, so it is
never done here even when both units look like concentrations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from labbox.extraction.values import canonical_unit


@dataclass(frozen=True)
class UnitDef:
    """One unit inside a family, expressed against the family's base unit."""

    family: str
    base: str
    # base_value = value * factor + offset
    factor: float
    offset: float = 0.0

    @property
    def affine(self) -> bool:
        return self.offset != 0.0 or self.factor != 1.0


# Canonical spelling -> definition. Spellings not listed here are unknown to this
# module even when a human could guess what they mean.
_UNITS: dict[str, UnitDef] = {
    # mass, base g
    "g": UnitDef("mass", "g", 1.0),
    "kg": UnitDef("mass", "g", 1000.0),
    "mg": UnitDef("mass", "g", 0.001),
    "µg": UnitDef("mass", "g", 0.000001),
    "ug": UnitDef("mass", "g", 0.000001),
    # volume, base L
    "L": UnitDef("volume", "L", 1.0),
    "mL": UnitDef("volume", "L", 0.001),
    "µL": UnitDef("volume", "L", 0.000001),
    "ul": UnitDef("volume", "L", 0.000001),
    "cm3": UnitDef("volume", "L", 0.001),
    "m3": UnitDef("volume", "L", 1000.0),
    # time, base s
    "s": UnitDef("time", "s", 1.0),
    "min": UnitDef("time", "s", 60.0),
    "h": UnitDef("time", "s", 3600.0),
    "d": UnitDef("time", "s", 86400.0),
    # length, base m
    "m": UnitDef("length", "m", 1.0),
    "cm": UnitDef("length", "m", 0.01),    "mm": UnitDef("length", "m", 0.001),
    "µm": UnitDef("length", "m", 0.000001),
    "um": UnitDef("length", "m", 0.000001),
    "nm": UnitDef("length", "m", 0.000000001),
    # temperature, base K
    "K": UnitDef("temperature", "K", 1.0),
    "°C": UnitDef("temperature", "K", 1.0, 273.15),
    # mass concentration, base mg/L
    "mg/L": UnitDef("mass_concentration", "mg/L", 1.0),
    "g/L": UnitDef("mass_concentration", "mg/L", 1000.0),
    "µg/L": UnitDef("mass_concentration", "mg/L", 0.001),
    "ug/L": UnitDef("mass_concentration", "mg/L", 0.001),
    "mg/mL": UnitDef("mass_concentration", "mg/L", 1000.0),
    "g/mL": UnitDef("mass_concentration", "mg/L", 1000000.0),
    # molar concentration, base mol/L
    "mol/L": UnitDef("molar_concentration", "mol/L", 1.0),
    "mmol/L": UnitDef("molar_concentration", "mol/L", 0.001),
    "µmol/L": UnitDef("molar_concentration", "mol/L", 0.000001),
    "nmol/L": UnitDef("molar_concentration", "mol/L", 0.000000001),
    # mass ratio, base mg/g
    "mg/g": UnitDef("mass_ratio", "mg/g", 1.0),
    "g/kg": UnitDef("mass_ratio", "mg/g", 1.0),
    "µg/g": UnitDef("mass_ratio", "mg/g", 0.001),
    # pressure, base kPa
    "kPa": UnitDef("pressure", "kPa", 1.0),
    "Pa": UnitDef("pressure", "kPa", 0.001),
    "atm": UnitDef("pressure", "kPa", 101.325),
    "bar": UnitDef("pressure", "kPa", 100.0),
    # percent and rpm are single-member families: no arithmetic conversion is
    # defined inside them, only spelling normalisation.
    "%": UnitDef("percent", "%", 1.0),
    "rpm": UnitDef("rpm", "rpm", 1.0),
}

# Spellings task 3.6 already canonicalises, plus the ones that only appear in CSV
# headers. Everything lower-cases here; the canonical symbol is the value.
_ALIASES: dict[str, str] = {
    "c": "°C",
    "°c": "°C",
    "℃": "°C",
    "摄氏度": "°C",
    "kelvin": "K",
    "k": "K",
    "l": "L",
    "升": "L",
    "ml": "mL",
    "毫升": "mL",
    "µl": "µL",
    "ul": "µL",
    "微升": "µL",
    "g": "g",
    "克": "g",
    "kg": "kg",
    "千克": "kg",
    "mg": "mg",
    "毫克": "mg",
    "µg": "µg",
    "ug": "µg",
    "微克": "µg",
    "s": "s",
    "sec": "s",
    "秒": "s",
    "min": "min",
    "minute": "min",
    "minutes": "min",
    "分钟": "min",
    "h": "h",
    "hour": "h",
    "hours": "h",
    "小时": "h",
    "d": "d",
    "day": "d",
    "days": "d",
    "天": "d",
    "米": "m",
    "meter": "m",
    "metre": "m",
    "cm": "cm",
    "厘米": "cm",
    "mm": "mm",
    "毫米": "mm",
    "µm": "µm",
    "um": "µm",
    "微米": "µm",
    "nm": "nm",
    "纳米": "nm",
    "mg/l": "mg/L",
    "毫克/升": "mg/L",
    "g/l": "g/L",
    "克/升": "g/L",
    "µg/l": "µg/L",
    "ug/l": "µg/L",
    "mg/ml": "mg/mL",
    "g/ml": "g/mL",
    "mol/l": "mol/L",
    "molar": "mol/L",
    "摩尔/升": "mol/L",
    "mmol/l": "mmol/L",
    "µmol/l": "µmol/L",
    "mg/g": "mg/g",
    "毫克/克": "mg/g",
    "g/kg": "g/kg",
    "µg/g": "µg/g",
    "%": "%",
    "％": "%",
    "percent": "%",
    "百分比": "%",
    "rpm": "rpm",
    "r/min": "rpm",
    "转/分": "rpm",
    "转每分": "rpm",
    "kpa": "kPa",
    "千帕": "kPa",
    "pa": "Pa",
    "atm": "atm",
    "大气压": "atm",
    "bar": "bar",
    "巴": "bar",
}

# The liter is ambiguous as a lone "l"/"L" alias in a token list; keep the explicit
# spellings first so the alias table above wins where it can.
for _canonical in list(_UNITS):
    _ALIASES.setdefault(_canonical.lower(), _canonical)


@dataclass(frozen=True)
class ConversionRule:
    """One explicit conversion, with the formula a reviewer can re-check."""

    rule_id: str
    family: str
    from_unit: str
    to_unit: str
    factor: float
    offset: float

    def apply(self, value: float) -> float:
        return value * self.factor + self.offset

    @property
    def formula(self) -> str:
        if self.offset == 0 and self.factor == 1:
            return f"{self.to_unit} = {self.from_unit}"
        if self.offset == 0:
            return f"{self.to_unit} = {self.from_unit} × {_number(self.factor)}"
        if self.factor == 1:
            sign = "+" if self.offset >= 0 else "−"
            return f"{self.to_unit} = {self.from_unit} {sign} {_number(abs(self.offset))}"
        sign = "+" if self.offset >= 0 else "−"
        return (
            f"{self.to_unit} = ({self.from_unit} {sign} {_number(abs(self.offset))})"
            f" × {_number(self.factor)}"
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "family": self.family,
            "from_unit": self.from_unit,
            "to_unit": self.to_unit,
            "factor": round(self.factor, 12),
            "offset": round(self.offset, 12),
            "formula": self.formula,
        }


def normalize_unit(unit: str | None) -> str | None:
    """Canonical spelling this module knows, or ``None`` when it cannot name it."""

    if unit is None:
        return None
    text = str(unit).strip()
    if not text:
        return None
    if text in ("m", "M"):
        # A lone m is metres or molarity; the request has to spell it out.
        return None
    alias = _ALIASES.get(text.lower())
    if alias:
        return alias
    canonical = canonical_unit(text)
    if canonical and canonical in _UNITS:
        return canonical
    # CSV headers often use "µg mL-1" style exponents.
    cleaned = (
        text.replace("·", "/")
        .replace("−", "-")
        .replace("^", "")
        .lower()
    )
    if cleaned.endswith("-1"):
        cleaned = cleaned[:-2] + "/l"
    for alias_text, canonical in _ALIASES.items():
        if cleaned == alias_text or cleaned.replace(" ", "") == alias_text.replace(" ", ""):
            return canonical
    return None


def unit_family(unit: str | None) -> str | None:
    canonical = normalize_unit(unit)
    if canonical is None:
        return None
    definition = _UNITS.get(canonical)
    return definition.family if definition else None


def unit_token(unit: str | None) -> str:
    """Comparison key for units: canonical when known, lower-cased text otherwise."""

    if unit is None:
        return ""
    return normalize_unit(unit) or str(unit).strip().lower()


def is_known(unit: str | None) -> bool:
    return normalize_unit(unit) is not None


def same_unit(left: str | None, right: str | None) -> bool:
    left_token, right_token = unit_token(left), unit_token(right)
    return bool(left_token) and left_token == right_token


def same_family(left: str | None, right: str | None) -> bool | None:
    """``None`` when either unit is unknown, so unknown never means compatible."""

    left_family, right_family = unit_family(left), unit_family(right)
    if left_family is None or right_family is None:
        return None
    return left_family == right_family


def conversion_rule(from_unit: str | None, to_unit: str | None) -> ConversionRule | None:
    """The explicit affine rule from ``from_unit`` to ``to_unit``, if one exists.

    Same-family units are not converted through an invented chain: the factor and
    offset are composed through the family base, which is arithmetic on the two
    table entries and nothing else. ``mol/L`` and ``mg/L`` are in different
    families, so no rule is returned for them.
    """

    source = normalize_unit(from_unit)
    target = normalize_unit(to_unit)
    if source is None or target is None or source == target:
        return None
    source_def, target_def = _UNITS.get(source), _UNITS.get(target)
    if source_def is None or target_def is None:
        return None
    if source_def.family != target_def.family:
        return None
    factor = source_def.factor / target_def.factor
    offset = (source_def.offset - target_def.offset) / target_def.factor
    return ConversionRule(
        rule_id=f"unit:{source_def.family}:{source}->{target}",
        family=source_def.family,
        from_unit=source,
        to_unit=target,
        factor=factor,
        offset=offset,
    )


def convert_values(values: Iterable[float], rule: ConversionRule) -> list[float]:
    return [round(rule.apply(float(value)), 12) for value in values]


def describe_rule(rule: ConversionRule) -> str:
    return f"{rule.formula}（规则 {rule.rule_id}）"


def _number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


def known_units() -> Sequence[str]:
    return tuple(sorted(_UNITS))
