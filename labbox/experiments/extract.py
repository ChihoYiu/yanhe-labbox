"""Rule-based `ExperimentInfo` built from a paper's own evidence spans.

Task 3.6 owns the extractor (`labbox.extraction`); this module is the *demo data
source* for task 3.7, and it emits task 3.6's contract objects so the card, the
citation layer and the reading view all read one model. Swapping in
`labbox.extraction.extract_experiments` changes nothing downstream.

The one rule this module never breaks: a value is a literal substring of the span it
cites. Patterns capture the number *and* its original unit text, so `raw_value` and
`unit` are quoted, not reformatted; anything the paper does not say stays `null` or
`[]` and the card renders 未报告 / 暂无出处.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Iterable

from labbox.extraction.models import (
    ExperimentInfo,
    StructuredValue,
    Variable,
    limitation_key,
    name_key,
    research_object_key,
)
from labbox.parsing.models import EvidenceSpan, ReviewStatus

# A number, optionally a range ("5 to 100"), tolerating thousands separators.
_NUM_BODY = r"\d+(?:[.,]\d+)?(?:\s*(?:to|~|–|-|至)\s*\d+(?:[.,]\d+)?)*"
# The named form is what a rule's own number is: rules may mention other numbers
# (an interval like "0.5 g in 0.1 L"), and `number` must stay unambiguous.
_NUM = f"(?P<number>{_NUM_BODY})"

# The unit is whatever immediately follows the rule's number, quoted as written:
# "degrees Celsius", "mg·L-1" and "摄氏度" all keep the paper's own spelling.
_UNIT_RE = re.compile(
    r"\s*(?P<unit>[A-Za-zµ°Ω%/][A-Za-zµ°Ω%/·^\-0-9]*(?:\s+(?:Celsius|Fahrenheit|kelvin))?"
    r"|摄氏度|华氏度|开尔文|分钟|小时|秒钟|秒|升|毫升|毫克|微克|克|目|倍)"
)

_SENTENCE_END_RE = re.compile(r"[.!?。！？]")

MAX_MATERIALS = 4
MAX_LIMITATIONS = 3


@dataclass(frozen=True)
class ValueRule:
    """One structured field, found by quoting the paper.

    `cue` is a context guard: the rule only applies to spans that also say `cue`,
    which keeps "800 degrees Celsius" out of the adsorption-temperature field when
    the sentence is about pyrolysis.
    """

    name: str
    bucket: str
    pattern: str
    cue: str | None = None
    data_type: str = "number"

    def compiled(self) -> re.Pattern[str]:
        pattern = re.compile(f"(?P<core>{self.pattern})")
        if "number" not in pattern.groupindex:
            raise ValueError(f"ValueRule {self.name} 的 pattern 必须包含 (?P<number>...)")
        return pattern


CONDITION_RULES: tuple[ValueRule, ...] = (
    # Pyrolysis first: it consumes its own temperature so the generic rule below
    # cannot hand the furnace temperature to the adsorption experiment.
    ValueRule("pyrolysis_temperature", "conditions",
              rf"{_NUM}\s*(?:degrees Celsius|°C|℃|摄氏度)", cue=r"pyrolys|calcin|热解|煅烧"),
    ValueRule("pyrolysis_time", "conditions",
              rf"{_NUM}\s*(?:min|hours?|小时|分钟)", cue=r"pyrolys|calcin|热解|煅烧"),
    ValueRule("temperature", "conditions", rf"{_NUM}\s*(?:degrees Celsius|°C|℃|摄氏度)"),
    ValueRule("contact_time", "conditions",
              rf"{_NUM}\s*(?:min|mins|minutes?|h\b|hours?|小时|分钟)",
              cue=r"contact|shaken|stirred|adsorb|equilibr|reaction|吸附|接触|振荡|反应"),
    ValueRule("adsorbent_dose", "conditions",
              rf"(?:dose|dosage|投加量|用量)\s*(?:was|of|为|＝|=|:)?\s*{_NUM}\s*"
              rf"(?:g/L|mg/L|g\s+in\s+{_NUM_BODY}\s*L|g|mg)",
              cue=r"adsorb|dose|dosage|投加|用量"),
    ValueRule("initial_concentration", "conditions",
              rf"(?:initial|初始)\s*(?:[A-Za-z\-]+\s+){{0,3}}?(?:concentration|浓度)?"
              rf"\s*(?:of|was|ranged from|为|=|:)?\s*{_NUM}\s*(?:mg/L|mg·L-1|ppm|µg/L|mg/kg)",
              cue=r"concentration|浓度"),
    ValueRule("agitation_speed", "conditions", rf"{_NUM}\s*rpm", cue=r"rpm"),
    ValueRule("sample_size", "conditions",
              rf"{_NUM}\s*(?:replicates?|parallel samples?|samples?|平行样|重复)",
              cue=r"replicate|parallel|sample size|平行|重复"),
    ValueRule("ph", "conditions", rf"[Pp][Hh]\s*(?:=|＝|:|of|约为|约)?\s*{_NUM}", cue=r"[Pp][Hh]|酸碱"),
    # Results last among numbers so mg/g never competes with mg/L for a condition.
    ValueRule("max_capacity", "results",
              rf"(?:Langmuir )?(?:maximum|equilibrium|平衡|最大)?\s*(?:capacity|吸附容量|吸附量)\s*"
              rf"(?:was|of|reached|达到|=|:)?\s*{_NUM}\s*(?:mg/g|cm3/g|m2/g)",
              cue=r"capacity|吸附量|吸附容量"),
    ValueRule("removal_rate", "results", rf"{_NUM}\s*(?:%|percent|per cent|百分比)",
              cue=r"removal|removed|去除|去掉"),
    ValueRule("correlation_coefficient", "results",
              rf"R[2²]\s*(?:above|of|>|=|is|was|达到|高于|大于)?\s*{_NUM}",
              cue=r"R[2²]|拟合优度"),
)

METHOD_VERBS: tuple[tuple[str, str, str], ...] = (
    # (canonical name, English verb pattern, Chinese verb pattern)
    ("pyrolysis", r"pyrolys\w*", r"热解"),
    ("grinding_sieving", r"ground|sieved|milled", r"研磨|过筛|粉碎"),
    ("mixing_shaking", r"shaken|stirred|mixed|agitated", r"振荡|搅拌|混合"),
    ("centrifugation", r"centrifug\w*", r"离心"),
    ("filtration", r"filter\w*", r"过滤|抽滤"),
    ("drying", r"dried|drying|oven-dried", r"干燥|烘干"),
    ("sonication", r"sonicat\w*", r"超声"),
    ("calibration", r"calibrat\w*", r"校准"),
)

MATERIAL_SUBJECT_RE = re.compile(
    # At most four leading words before the passive verb: "Rice husk was pyrolysed"
    # names a material, "Intraparticle diffusion contributed but was not" does not.
    r"^(?P<material>[A-Z][A-Za-z]+(?: [A-Za-z]+){0,3})\s+(?:was|were)\s+"
)
MATERIAL_SUBJECT_ZH_RE = re.compile(r"^(?P<material>[\u4e00-\u9fff]{2,8}?)(?:在|经|被)")
# Subjects that are measurements or discourse, not substances: "Adsorbent dose was
# 0.5 g" is a condition, and calling "Adsorbent dose" a material would be a guess.
NON_MATERIALS = frozenset(
    {
        "dose", "dosage", "concentration", "capacity", "rate", "time", "temperature",
        "model", "constant", "removal", "content", "amount", "volume", "mass", "speed",
        "experiment", "test", "trial", "assay", "analysis", "result", "study", "sample",
        "solution", "step", "order", "diffusion", "but", "and", "or", "not", "with",
        "投加量", "浓度", "吸附量", "去除率", "时间", "温度", "模型", "体积", "用量",
        "实验", "试验", "结果", "结论", "分析", "样品", "表明", "讨论",
    }
)

RESEARCH_OBJECT_RULES: tuple[str, ...] = (
    r"以(?P<core>[^，。；]{2,30}?)为(?:吸附剂|催化剂|光催化剂|电极|材料|样品)",
    r"(?P<core>[A-Za-z][A-Za-z \-]{2,60}?)\s+(?:was|were|has been|have been|is|are)\s+"
    r"(?:[\w\-]+\s+){0,5}?(?:used|employed|applied|selected|prepared|proposed|introduced"
    r"|evaluated|developed|tested)\s+as\s+"
    r"(?:a|an|the)?\s*(?:[\w\-]+\s+){0,3}?(?:adsorbent|biosorbent|catalyst|photocatalyst|electrode)",
)

LIMITATION_CUES: tuple[str, ...] = (
    r"limitation", r"not\s+considered", r"cannot\s+", r"remains\s+to", r"only\s+applies",
    r"drawback", r"unclear", r"未考虑", r"未验证", r"局限", r"不足", r"有待", r"暂不", r"未能",
)

EXPERIMENT_NAME_RE = re.compile(
    # A treatment-group label needs a qualifier: a bare "实验" from "实验表明" is a
    # discourse marker, not a name, so the CJK branch requires two characters before it.
    r"(?P<core>(?:[A-Za-z]{3,20}\s+){0,2}(?:experiments|tests|assays|trials)"
    r"|[\u4e00-\u9fff]{2,8}(?:实验|试验))"
)


def extract_experiment(
    *,
    box_id: str,
    paper_id: str,
    spans: Iterable[EvidenceSpan],
    name: str | None = None,
) -> ExperimentInfo:
    """Build one card out of the paper's spans, citing every field it fills.

    Only spans of the given paper are used, and each field cites just the span it was
    read from — the record-level `evidence_ids` is the union, computed afterwards.
    """

    items: list[EvidenceSpan] = [
        span for span in spans if span.paper_id == paper_id and span.box_id == box_id
    ]
    work = {span.id: span.text for span in items}
    procedure_first = _procedure_first(items)

    experiment = ExperimentInfo(
        id=_stable_id(box_id, paper_id),
        box_id=box_id,
        paper_id=paper_id,
        name=name,
        review_status=ReviewStatus.PENDING.value,
    )

    if experiment.name is None:
        # A caller-supplied name has no span behind it, so nothing is cited for it
        # and the card renders it without a "查看依据" link rather than a fake one.
        experiment.name, name_evidence = _first_core(items, work, [EXPERIMENT_NAME_RE.pattern])
        if name_evidence:
            experiment.set_field_evidence(name_key(), [name_evidence])

    research_object, object_evidence = _first_core(items, work, RESEARCH_OBJECT_RULES)
    if research_object:
        experiment.research_object = research_object
        experiment.set_field_evidence(research_object_key(), [object_evidence])

    for rule in CONDITION_RULES:
        # Conditions and operations are stated in the methods section; an abstract or
        # introduction that restates one is the weaker source, so it is tried last.
        source = procedure_first if rule.bucket == "conditions" else items
        found = _match_rule(source, work, rule)
        if found is None:
            continue
        value, evidence_id = found
        value.evidence_ids.append(evidence_id)
        getattr(experiment, rule.bucket).append(value)
        role = _role_of(value.raw_value) if rule.bucket == "conditions" else "dependent"
        # A number quoted from one sentence cannot show whether the paper varied
        # it, so the role is an inference and says so — and only what the paper
        # varied (a stated range) or what it measured earns a `variables` row.
        # A parameter held fixed is a condition, not a second copy of itself.
        if role in ("independent", "dependent"):
            experiment.variables.append(
                Variable(
                    name=value.name,
                    raw_value=value.raw_value,
                    normalized_value=value.normalized_value,
                    normalized_unit=value.normalized_unit,
                    unit=value.unit,
                    evidence_ids=[evidence_id],
                    role=role,
                    data_type=rule.data_type,
                    review_status=ReviewStatus.NEEDS_REVIEW.value,
                )
            )

    _fill_methods(experiment, procedure_first)
    _fill_materials(experiment, procedure_first)
    _fill_limitations(experiment, items)

    experiment.refresh_evidence_ids()
    return experiment


def _procedure_first(spans: list[EvidenceSpan]) -> list[EvidenceSpan]:
    """Methods-section spans first, document order preserved inside each group."""

    return sorted(spans, key=lambda span: 0 if span.section == "Methods" else 1)


def _stable_id(box_id: str, paper_id: str) -> str:
    """Same paper in the same box yields the same card id across runs.

    Re-running the demo then replaces the card instead of stacking a second copy of
    the same paper next to it.
    """

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"labbox:experiment:{box_id}:{paper_id}"))


def _match_rule(
    items: list[EvidenceSpan], work: dict[str, str], rule: ValueRule
) -> tuple[StructuredValue, str] | None:
    if rule.cue:
        cue = re.compile(rule.cue, re.IGNORECASE)
    else:
        cue = None
    pattern = rule.compiled()
    for span in items:
        text = work[span.id]
        if not text:
            continue
        if cue and not cue.search(span.text):
            continue
        match = pattern.search(text)
        if not match:
            continue
        value = _value_from_match(rule, match)
        start, end = match.span("core")
        work[span.id] = f"{text[:start]}{' ' * (end - start)}{text[end:]}"
        return value, span.id
    return None


def _value_from_match(rule: ValueRule, match: re.Match[str]) -> StructuredValue:
    """Quote "number + unit" out of the span, as the paper wrote it.

    The rule's cue words ("equilibrium capacity reached") stay in the cited span and
    out of `raw_value`: the label on the card already names the field, and a value of
    "1.200 mg/g" is checkable against the sentence at a glance.
    """

    core = match.group("core")
    number = match.group("number")
    tail = core[match.start("number") - match.start("core") :]
    unit_match = _UNIT_RE.match(tail, len(number))
    raw = tail[: unit_match.end()].strip() if unit_match else number.strip()
    unit = unit_match.group("unit").strip() if unit_match else None
    return StructuredValue(
        name=rule.name,
        raw_value=raw,
        normalized_value=_number(number),
        normalized_unit=unit,
        unit=unit,
        evidence_ids=[],  # filled by the caller, which knows the span
        review_status=ReviewStatus.PENDING.value,
    )


def _number(text: str) -> float | None:
    """A single number becomes a float; a range stays only in `raw_value`.

    "5 to 100" has no faithful scalar form, and the contract forbids squeezing it
    into `normalized_value` — that column is for confirmed conversions.
    """

    cleaned = text.strip().replace(" ", "")
    if not re.fullmatch(r"\d+(?:[.,]\d{1,6})?", cleaned):
        return None
    return float(cleaned.replace(",", "."))


def _role_of(raw_value: str | None) -> str:
    """A spanned range means the paper varied that quantity; a point value does not."""

    if raw_value and re.search(
        rf"{_NUM_BODY}\s*(?:to|~|–|-|至)\s*{_NUM_BODY}", raw_value
    ):
        return "independent"
    return "control"


def _first_core(
    items: list[EvidenceSpan], work: dict[str, str], patterns: Iterable[str]
) -> tuple[str | None, str | None]:
    """First phrase matched by any pattern, plus the span it was read out of."""

    for pattern in patterns:
        compiled = re.compile(pattern)
        for span in items:
            text = work[span.id]
            if not text:
                continue
            match = compiled.search(text)
            if match:
                start, end = match.span("core")
                work[span.id] = f"{text[:start]}{' ' * (end - start)}{text[end:]}"
                return match.group("core").strip(), span.id
    return None, None


def _fill_methods(experiment: ExperimentInfo, items: list[EvidenceSpan]) -> None:
    """One row per operation verb, quoting the sentence that describes it.

    Quoted from the pristine span: a number inside that sentence may already be a
    `conditions` row, and two fields citing the same sentence is normal — punching
    the consumed numbers out of the text would hand the card a mangled quote.
    """

    for name, en, zh in METHOD_VERBS:
        cue = re.compile(rf"\b(?:{en})\b|{zh}", re.IGNORECASE)
        for span in items:
            match = cue.search(span.text)
            if not match:
                continue
            experiment.methods.append(
                StructuredValue(
                    name=name,
                    raw_value=_sentence_containing(span.text, match.start()),
                    evidence_ids=[span.id],
                    review_status=ReviewStatus.PENDING.value,
                )
            )
            break


def _fill_materials(experiment: ExperimentInfo, items: list[EvidenceSpan]) -> None:
    seen: set[str] = set()
    for span in items:
        for pattern in (MATERIAL_SUBJECT_RE, MATERIAL_SUBJECT_ZH_RE):
            match = pattern.search(span.text)
            if not match:
                continue
            phrase = match.group("material").strip()
            if len(phrase) < 2 or phrase in seen:
                continue
            if _is_measurement(phrase):
                continue
            seen.add(phrase)
            experiment.materials.append(
                StructuredValue(
                    name=_slug(phrase),
                    raw_value=phrase,
                    evidence_ids=[span.id],
                    review_status=ReviewStatus.PENDING.value,
                )
            )
        if len(experiment.materials) >= MAX_MATERIALS:
            return


def _fill_limitations(
    experiment: ExperimentInfo, items: list[EvidenceSpan]
) -> None:
    """Quoted sentences where the paper hedges, each citing its own span.

    `limitations` is a `string[]`, so there is no nested object to hold
    `evidence_ids`: the id goes into `ExperimentInfo.field_evidence` under
    `limitations[i]`, which is what keeps limitation 2 from borrowing limitation 1's
    source.
    """

    for pattern in LIMITATION_CUES:
        cue = re.compile(pattern, re.IGNORECASE)
        for span in items:
            match = cue.search(span.text)
            if not match:
                continue
            sentence = _sentence_containing(span.text, match.start())
            if not sentence or sentence in experiment.limitations:
                continue
            experiment.limitations.append(sentence)
            experiment.set_field_evidence(
                limitation_key(len(experiment.limitations) - 1), [span.id]
            )
        if len(experiment.limitations) >= MAX_LIMITATIONS:
            return


def _is_measurement(phrase: str) -> bool:
    lowered = phrase.lower()
    return any(word in lowered for word in NON_MATERIALS)


def _slug(phrase: str) -> str:
    ascii_only = re.sub(r"[^a-z0-9]+", "_", phrase.lower()).strip("_")
    # A Chinese phrase has no latin to slug: keep the quoted wording as the name
    # rather than inventing an English label the paper never used.
    return ascii_only or phrase


def _sentence_containing(text: str, position: int) -> str:
    """The sentence around `position`, quoted from `text` — boundaries only cut."""

    start = 0
    for match in _SENTENCE_END_RE.finditer(text):
        if match.end() > position:
            return text[start : match.end()].strip()
        start = match.end()
    return text[start:].strip()
