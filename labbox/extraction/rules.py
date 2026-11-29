"""Evidence-only extraction rules (task 3.6).

Every rule matches wording *inside an `EvidenceSpan`* and captures the paper's
own expression into a group named ``value``. Two properties are enforced by
design, not by convention:

* a capture is always a verbatim substring of the fragment, so `raw_value`
  cannot be paraphrased, translated or remembered from another paper;
* a rule only fires on constructions that state the fact ("was pyrolysed at",
  "投加量为", "denoted as"), never on a domain keyword list, so an unfamiliar
  material or model produces no entry instead of a guess.

Coverage is therefore bounded by these tables. Whatever they do not match stays
absent and is reported through `warnings`, which is what makes the outcome
``partial`` instead of quietly incomplete.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .values import NUM_TEXT, normalize_space, value_group

FLAGS = re.IGNORECASE

V = value_group("value")
_PYROLYSIS_WORDS = r"pyrolys\w*|carboni[sz]\w*|calcine\w*|热解|炭化|煅烧"
_TEMP_UNITS = r"degrees celsius|degree celsius|celsius|deg c|°c|℃|摄氏度"
_TEMP_VALUE = rf"(?P<value>{NUM_TEXT}\s*(?:{_TEMP_UNITS}))"
_SPEED_VALUE = rf"(?P<value>{NUM_TEXT}\s*(?:rpm|r/min|转每(?:每)?分))"


@dataclass(frozen=True)
class ValueRule:
    """One standard field name, plus the paper constructions that state it.

    `context` must also match the sentence (CJK word order is too free for one
    pattern to carry both the field name and its value); `exclude` vetoes a rule,
    which is how a pyrolysis temperature stops being reported as the batch
    temperature. `name_from_value` derives the snake_case field name from the
    paper's own phrase, used for materials, models and techniques. `qualitative`
    marks a phrase that states no measured quantity, so no unit or normalised
    number is ever read out of it.
    """

    name: str
    pattern: re.Pattern
    context: re.Pattern | None = None
    exclude: re.Pattern | None = None
    name_from_value: bool = False
    qualitative: bool = False

    def match(self, text: str) -> list[re.Match]:
        if self.context and not self.context.search(text):
            return []
        if self.exclude and self.exclude.search(text):
            return []
        return list(self.pattern.finditer(text))


def _c(pattern: str) -> re.Pattern:
    return re.compile(pattern, FLAGS)


def _rule(
    name: str,
    pattern: str,
    *,
    context: str | None = None,
    exclude: str | None = None,
    name_from_value: bool = False,
    qualitative: bool = False,
) -> ValueRule:
    return ValueRule(
        name=name,
        pattern=_c(pattern),
        context=_c(context) if context else None,
        exclude=_c(exclude) if exclude else None,
        name_from_value=name_from_value,
        qualitative=qualitative,
    )


CONDITION_RULES: tuple[ValueRule, ...] = (
    # --- preparation stage -------------------------------------------------
    _rule("pyrolysis_temperature", rf"(?:pyrolys\w*|carboni[sz]\w*|calcined)\s+(?:at|to)\s+{_TEMP_VALUE}"),
    _rule("pyrolysis_temperature", rf"(?:在|于)\s*{_TEMP_VALUE}", context=_PYROLYSIS_WORDS),
    _rule("pyrolysis_temperature", rf"(?:和|与)\s*{_TEMP_VALUE}\s*(?=[^。；]*{_PYROLYSIS_WORDS})"),
    _rule("pyrolysis_time", rf"(?:pyrolys\w*|carboni[sz]\w*|calcined)[^.;]{{0,60}}?\s+for\s+{V}"),
    _rule("pyrolysis_time", rf"(?:热解|炭化|煅烧)[^，。；]{{0,8}}?{V}"),
    _rule("atmosphere", r"under\s+(?P<value>nitrogen(?:\s+flow)?|argon(?:\s+flow)?|helium(?:\s+flow)?|an inert (?:gas )?atmosphere|vacuum)", qualitative=True),
    _rule("atmosphere", r"(?:在|于)\s*(?P<value>限氧|氮气|氩气|真空)(?:\s*(?:气?流?|气氛?))?\s*(?=下)", qualitative=True),
    _rule("particle_size", rf"sieved\s+through\s+{V}"),
    _rule("particle_size", rf"过\s*{V}\s*(?:筛|孔)?"),
    # --- adsorption test stage --------------------------------------------
    _rule("temperature", rf"(?:at|and)\s+{_TEMP_VALUE}", exclude=_PYROLYSIS_WORDS),
    _rule("temperature", rf"(?:temperature)\s+(?:was|were|of|held at|maintained at|set to)?\s*{V}", exclude=_PYROLYSIS_WORDS),
    _rule("temperature", rf"(?:温度|反应温度|吸附温度|体系温度)\s*(?:为|是|达到|控制在|保持在)?\s*{V}", exclude=_PYROLYSIS_WORDS),
    _rule("shaking_speed", rf"(?:at|and|speed|stir(?:ring|red)?|agitation|shaking)\s+(?:was|were|of|at|:)?\s*{_SPEED_VALUE}", exclude=r"热解|pyrolys"),
    _rule("shaking_speed", rf"(?:转速|搅拌速度)\s*(?:为|是|达到|控制在)?\s*{V}"),
    _rule("adsorbent_dose", rf"(?:adsorbent|biochar|sorbent|catalyst)\s+dose\s+(?:was|were|of|is|:)?\s*{V}"),
    _rule("adsorbent_dose", rf"dose\s+(?:of|was|were|:)?\s*{V}"),
    _rule("adsorbent_dose", rf"(?:投加量|用量|加入量|投加)\s*(?:为|是|达到|控制在)?\s*{V}"),
    _rule("adsorbent_dose", rf"(?P<value>{NUM_TEXT}\s*(?:g\s*/\s*l|mg\s*/\s*l|克/升|毫克/升))\s*(?:的)?(?:投加量|吸附剂|生物炭|adsorbent|biochar)"),
    _rule("adsorbent_dose", rf"(?:投加量为|投加)\s*{V}"),
    _rule("solution_volume", rf"in\s+{V}", context=r"solution|aqueous|flask|beaker|volum|去离子|蒸馏水"),
    _rule("solution_volume", rf"(?:溶液|水)体积\s*(?:为|是)?\s*{V}"),
    _rule(
        "initial_concentration",
        rf"initial\s+(?:[a-z0-9\-.]+\s+){{0,3}}concentration\s+(?:range(?:d)?\s+(?:from)?|ranged|was|were|of|:|=)?\s*{V}",
    ),
    _rule(
        "initial_concentration",
        rf"初始(?:[^\s，。；]{{0,6}})?浓度\s*(?:范围|分别为|为|是|达到)?\s*{V}",
    ),
    _rule("ph", rf"\bph\s*(?:value)?\s*(?:was|were|of|=|:|：)?\s*{V}"),
    _rule("ph", rf"(?:adjusted|set)\s+(?:to|at)\s+{V}", context=r"\bph\b"),
    _rule("ph", rf"(?:调至|调节至|调整至|控制在)\s*{V}", context=r"ph|酸|碱"),
    _rule("contact_time", rf"(?:contact|reaction|equilibration)\s+time\s+(?:was|of|=|:)?\s*{V}"),
    _rule("contact_time", rf"(?:within|after)\s+{V}", exclude=_PYROLYSIS_WORDS),
    _rule("contact_time", rf"(?:反应|接触|吸附)时间\s*(?:为|是|达到|控制在)?\s*{V}"),
    _rule("contact_time", rf"(?:在|经)\s*{V}\s*(?:内|以内|之内)"),
    _rule(
        "cycle_number",
        rf"(?:for|of)\s+{V}\s*(?:cycles?|runs?)",
        context=r"regenerat|reuse|recycl|desorb|cycle",
    ),
    _rule("cycle_number", rf"(?:循环|重复)(?:使用|吸附)?\s*(?:次数)?\s*(?:为|是)?\s*{V}"),
    _rule("measurement_error", rf"(?:error|deviation|uncertainty)\s+(?:was|were|of|is|=)?\s*{V}"),
)

MATERIAL_RULES: tuple[ValueRule, ...] = (
    _rule(
        "material",
        r"(?P<value>[a-z][a-z0-9\-]{1,30}(?:\s+[a-z][a-z0-9\-]{1,30}){0,3})"
        r"\s+(?:was|were|is|are)\s+(?:pyrolysed|pyrolyzed|carbonized|carbonised|calcined"
        r"|used|obtained|purchased|supplied|added|mixed|dried|crushed|ground|washed|sonicated)",
        name_from_value=True,
    ),
    _rule(
        "material",
        r"(?:using|with)\s+(?P<value>[a-z][a-z0-9\- ]{1,40}?)\s+(?:as|for)\s+(?:the\s+)?"
        r"(?:adsorbent|catalyst|adsorbate|reagent|standard|model pollutant)",
        name_from_value=True,
    ),
    _rule("hydrochloric_acid", r"(?:with|in|using)\s+(?P<value>[\d.,]+\s*[A-Za-zµ%/·\-.]{0,8}\s*(?:hcl|hydrochloric acid|盐酸))"),
    _rule("sodium_hydroxide", r"(?:with|in|using)\s+(?P<value>[\d.,]+\s*[A-Za-zµ%/·\-.]{0,8}\s*(?:naoh|sodium hydroxide|氢氧化钠))"),
    _rule(
        "material",
        r"(?:以|用)\s*(?P<value>[^，。；、]{2,20}?)\s*(?:为|作)(?:吸附剂|材料|原料|催化剂|光催化剂|标准)",
        name_from_value=True,
    ),
    _rule("material", r"(?P<value>[^，。；、\s]{2,16}?)(?:购于|购自|来源于)", name_from_value=True),
    _rule("material", r"(?:在|于)\s*(?P<value>限氧|氮气|氩气|真空)(?=\s下)", name_from_value=True),
)

METHOD_RULES: tuple[ValueRule, ...] = (
    _rule(
        "kinetic_model",
        r"(?P<value>pseudo-(?:first|second)-order)(?:\s+(?:model|kinetics|equation|rate))?",
        name_from_value=True,
    ),
    _rule("kinetic_model", r"(?P<value>拟[一二]级(?:动力学)?(?:模型)?)", name_from_value=True),
    _rule(
        "isotherm_model",
        r"(?P<value>langmuir|freundlich|temkin|dubinin[- ]radushkevich)(?:\s+(?:isotherm|isotherms|model|equation))?",
        context=r"isotherm|model|capacity|fitted|fit|linear|maximum",
        name_from_value=True,
    ),
    _rule(
        "isotherm_model",
        r"(?P<value>(?:兰缪尔|朗缪尔|朗格缪尔|弗罗因德利希|langmuir|freundlich)(?:等温(?:线|吸附)?模型|模型|等温线)?)",
        context=r"模型|等温|拟合|容量",
        name_from_value=True,
    ),
    _rule(
        "diffusion_model",
        r"(?P<value>intraparticle\s+diffusion)(?:\s+(?:model|equation|kinetics))?",
        name_from_value=True,
    ),
    _rule("batch_experiment", r"(?P<value>batch\s+(?:adsorption\s+)?(?:experiments?|tests?|studies))", name_from_value=True),
    _rule("batch_experiment", r"(?P<value>(?:吸附|批次|静态|振荡)(?:实验|试验))", name_from_value=True),
    _rule("pyrolysis", r"(?P<value>slow\s+pyrolysis|pyrolys(?:is|ed|e|ation))", name_from_value=True),
    _rule("pyrolysis", r"(?P<value>(?:限氧|缺氧|惰性气氛)?(?:热解|炭化|煅烧))", name_from_value=True),
    _rule(
        "characterisation_technique",
        r"(?P<value>BET\s+(?:surface area|isotherms?)|sem(?:-eds)?|xrd|ftir|tga|xps|zeta potential)"
        r"(?:\s+(?:analysis|analyses|measurements?|spectra|patterns?|isotherms?|micrographs?))?",
        context=r"measur|analys|characteri|surface area|determin|表征|测定|分析",
        name_from_value=True,
    ),
    _rule("regeneration_method", r"(?P<value>desorption|regenerat(?:ion|ed|ing)|reusabilit\w*|recycl\w*)", name_from_value=True),
    _rule("regeneration_method", r"(?P<value>(?:解吸|再生|循环使用|重复使用))", name_from_value=True),
    _rule("sieving", r"(?P<value>grinding and sieving|ball[- ]milled|sieved)", name_from_value=True),
    _rule("sieving", r"(?P<value>研磨(?:过)?[^，。；]{0,8}?(?:目筛|筛))", name_from_value=True),
    _rule("ph_adjustment", r"(?P<value>\bph\s+(?:was|were)\s+(?:adjusted|set)(?:\s+to|\s+with)?)"),
    _rule("ph_adjustment", r"(?P<value>\bph\s*(?:用[^，。；]{0,14}?)?(?:调至|调节至|调整))"),
)

RESULT_RULES: tuple[ValueRule, ...] = (
    _rule(
        "equilibrium_capacity",
        rf"(?:equilibrium|maximum|saturation)\s+(?:adsorption\s+)?capacity\s+(?:of|was|were|reached|=|:)?\s*{V}",
    ),
    _rule("equilibrium_capacity", rf"(?:adsorption\s+capacity|吸附量)\s+(?:of|was|were|reached|=|:)?\s*{V}"),
    _rule("equilibrium_capacity", rf"(?:平衡|最大|饱和)吸附量\s*(?:可达|达到|为|是|=)?\s*{V}"),
    _rule("equilibrium_capacity", rf"\bq\s*e\b\s*(?:=|was|is|of)?\s*{V}"),
    _rule(
        "removal_efficiency",
        rf"(?:removed|adsorbed)\s+{V}",
        context=r"removal|removed|remove|efficiency|percent|%|去除",
    ),
    _rule("removal_efficiency", rf"removal\s+(?:efficiency|rate|percentage)\s*(?:was|were|reached|of|=|:)?\s*{V}"),
    _rule("removal_efficiency", rf"(?:对[^，。；]{{0,14}}?的)?去除率\s*(?:达到|为|是|最高|平均)?\s*{V}"),
    _rule("removal_efficiency", rf"去除(?:了|掉)?\s*{V}"),
    _rule("coefficient_of_determination", rf"\br\^?\s*2\s*(?:value)?\s*(?:of|was|were|is|=|>)?\s*{V}"),
    _rule("coefficient_of_determination", rf"(?:拟合优度|相关系数)\s*(?:达到|大于|为|是|=)?\s*{V}"),
    _rule(
        "rate_constant",
        r"(?P<value>(?:rate constant\s+)?k\s*[12]\s+(?:decreased|increased|rose|fell|varied|changed))",
        qualitative=True,
    ),
    _rule(
        "rate_constant",
        r"(?P<value>速率常数[^，。；]{0,16}?(?:减小|增大|升高|降低|增加|变化))",
        qualitative=True,
    ),
    _rule(
        "retained_capacity",
        rf"(?:remained|retained|maintained|kept)\s+{V}",
        context=r"after|cycle|regenerat|reuse|third|second",
    ),
    _rule(
        "removal_performance",
        r"(?P<value>[a-z][a-z0-9\s\-]{4,60}?(?:efficiently|effectively|almost completely))",
        qualitative=True,
    ),
)

# --- research object --------------------------------------------------------
# Whole phrases, kept verbatim, so that `research_object` is quotable: target
# and material as the paper wrote them. Only constructions that state the pair
# ("X removal by Y", "以 Y 为吸附剂") qualify, and a bare material noun does not.
OBJECT_PATTERNS: tuple[re.Pattern, ...] = (
    _c(
        r"(?P<value>[a-z][a-z0-9\-]{1,30}(?:\s+[a-z][a-z0-9\-]{1,30}){0,2}"
        r"\s+(?:adsorption|removal|sorption|degradation)\s+by\s+[a-z][a-z0-9\-]{1,30}"
        r"(?:\s+[a-z][a-z0-9\-]{1,30}){0,3})"
    ),
    _c(r"(?P<value>removal\s+of\s+[a-z][a-z0-9\- ]{2,40}?\s+by\s+[a-z][a-z0-9\-]{1,30}(?:\s+[a-z][a-z0-9\-]{1,30}){0,3})"),
    _c(r"(?:以|用)\s*(?P<value>[^，。；、]{2,24}?)\s*(?:为|作)(?:吸附剂|材料|原料|催化剂|光催化剂)"),
)

# Syntactic boundary words. These lists say what a noun phrase cannot start or
# end with in English; they carry no chemistry, so trimming with them never adds
# information the fragment did not state.
_PHRASE_STOP = frozenset(
    {
        "at", "in", "on", "by", "of", "with", "and", "or", "the", "a", "an", "to",
        "for", "from", "under", "over", "as", "is", "are", "was", "were",
        "prepared", "produced", "pyrolysed", "pyrolyzed", "carbonized", "carbonised",
        "calcined", "modified", "synthesized", "made", "used", "developed",
    }
)
_PHRASE_HEAD_STOP = frozenset(
    {
        "and", "or", "the", "a", "an", "then", "also", "only", "just", "both", "its",
        "their", "this", "that", "it", "we", "in", "on", "by", "with", "from", "to",
        "of", "for", "but", "while", "whereas", "以及", "并", "且", "该", "本", "其",
        "evaluate", "evaluated", "investigate", "investigated", "study", "studied",
        "examine", "examined", "assess", "assessed", "determine", "determined",
        "measure", "measured", "compare", "compared", "report", "reported",
        "perform", "performed", "conduct", "conducted", "test", "tested",
        "explore", "explored", "quantify", "quantified", "monitor", "monitored",
    }
)
# A phrase ending on one of these is a counting word for runs, not a substance:
# "A second batch was pyrolysed" states no new material.
_NON_ENTITY_TAIL = frozenset(
    {
        "batch", "batches", "set", "sets", "group", "groups", "replicate", "replicates",
        "trial", "trials", "run", "runs", "sample", "samples", "experiment", "experiments",
        "test", "tests", "time", "times", "portion", "portions", "aliquot", "aliquots",
    }
)


def trim_phrase(value: str) -> str:
    """Trim function words off both ends of a captured phrase."""

    words = [word for word in normalize_space(value).split(" ") if word]
    lowered = [word.lower().strip("-.,;:，、") for word in words]
    while words and lowered[0] in _PHRASE_HEAD_STOP:
        words.pop(0)
        lowered.pop(0)
    while len(words) > 1 and lowered[-1] in _PHRASE_STOP:
        words.pop()
        lowered.pop()
    return " ".join(words).strip(" .,;:，、")


def names_entity(phrase: str) -> bool:
    """False when the phrase only counts experimental runs or groups."""

    words = [word for word in normalize_space(phrase).lower().split(" ") if word]
    return bool(words) and words[-1].strip("-.,;:") not in _NON_ENTITY_TAIL


# A method is something the authors *did*, so the sentence has to narrate an
# action. Without this guard the running title "…: Effects of Pyrolysis
# Temperature and Dose" would be filed as a method step.
_NARRATIVE_RE = re.compile(
    r"\b(?:was|were|is|are|been|being|perform(?:ed|s)?|conduct(?:ed|s)?|carry|carried"
    r"|use[sd]?|prepared?|measure[d]?|determine[d]?|adjust(?:ed|s)?|analysed|analyzed"
    r"|heated|maintained|mixed|calcined|pyrolysed|pyrolyzed|synthesi[sz]ed|equilibrat\w*)"
    r"\b|(?:使用|采用|通过|将|在|经|分别|购于|调至|测定|进行)",
    re.IGNORECASE,
)


def narrates_procedure(text: str) -> bool:
    return bool(_NARRATIVE_RE.search(text))

# --- explicitly stated limitations -----------------------------------------
# Scope statements only: nothing here infers a limitation from domain knowledge.
LIMITATION_PATTERNS: tuple[re.Pattern, ...] = (
    _c(
        r"\b(?:was|were|has been|have been|is|are)\s+not\s+(?:tested|examined|considered"
        r"|evaluated|investigated|measured|addressed|included|verified|studied|covered"
        r"|quantified|monitored)\b"
    ),
    _c(r"\bdid\s+not\s+(?:include|cover|test|examine|consider|evaluate|address)\b"),
    _c(r"\bnot\s+(?:within|beyond)\s+the\s+scope\b"),
    _c(r"\blimitations?\b"),
    _c(r"\bremains?\s+to\s+be\b"),
    _c(r"\bfurther\s+(?:studies|research|work|experiments?)\b"),
    _c(r"\b(?:should|need)\s+to\s+be\s+(?:further\s+)?(?:studied|examined|verified)\b"),
    _c(r"\bcannot\s+be\s+(?:generalized|generalised|extended|extrapolated)\b"),
    _c(r"\bonly\s+[a-z0-9\s\-]{2,40}?\s+(?:was|were)\s+(?:tested|examined|studied|considered|used)\b"),
    _c(r"\bwas\s+limited\s+to\b"),
    _c(r"未(?:曾)?(?:验证|考察|考虑|测试|评估|研究|涉及|讨论|量化)"),
    _c(r"没有(?:考虑|验证|讨论|涉及)"),
    _c(r"仅(?:考察|限于|适用于|测试|研究|讨论|使用|验证)"),
    _c(r"(?:局限性?|不足之处|有待(?:进一步)?(?:研究|验证|考察))"),
    _c(r"尚未(?:验证|考察|研究|讨论)"),
    _c(r"不适用(?:于)?"),
    _c(r"无法(?:解释|推广|外推)"),
    _c(r"需要?(?:后续|进一步)(?:研究|验证|实验)"),
)

# --- experiment stages ------------------------------------------------------
# The stage key is internal bookkeeping used to keep records apart; the label
# shown in `ExperimentInfo.name` is always the paper's own words (group 0).
# Priority matters: a sentence about the BET area of a pyrolysed sample is
# characterisation, not preparation.
STAGE_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("regeneration", _c(r"desorption|regenerat\w*|reusabilit\w*|recycl\w*|(?:解吸|再生|循环使用|重复使用)")),
    (
        "characterisation",
        _c(
            r"BET\s+(?:surface area|isotherms?)|\bSEM\b|\bXRD\b|\bFTIR\b|\bTGA\b|\bXPS\b"
            r"|zeta potential|surface area|pore (?:structure|diameter|volume|size)"
            r"|(?:表征|比表面积|孔结构|孔容|孔径)"
        ),
    ),
    ("preparation", _c(r"pyrolys\w*|carboni[sz]\w*|calcined|(?:热解|炭化|煅烧|制备)")),
    (
        "adsorption_test",
        _c(
            r"batch\s+(?:adsorption\s+)?(?:experiments?|tests?|studies)|adsorption\s+(?:experiments?"
            r"|tests?|kinetics?|isotherms?)|kinetic\w*|isotherm\w*|langmuir|pseudo-"
            r"|(?:吸附实验|动力学|等温|去除率|吸附量)"
        ),
    ),
)

STAGE_LABELS: dict[str, str] = {
    "preparation": "制备/热解阶段",
    "characterisation": "表征阶段",
    "adsorption_test": "吸附实验阶段",
    "regeneration": "再生/循环阶段",
    "unspecified": "未标明阶段",
}

# --- sample / treatment-group markers ---------------------------------------
CODE_DEFINITION_PATTERNS: tuple[re.Pattern, ...] = (
    _c(
        r"(?:denoted|designated|labelled|labeled|named|recorded|referred to)\s+(?:as|to)?\s*"
        r"(?P<codes>[A-Za-z][A-Za-z0-9\-]{1,15}(?:\s*(?:,|、|and|/|与|和)\s*[A-Za-z]?[A-Za-z0-9\-]{1,15}){0,6})"
    ),
    _c(r"(?:记为|编号为|标记为|命名为|分别记作|分别命名为|简称为)(?P<codes>[A-Za-z0-9\-，、与和\s]{2,40})"),
)
NAMED_GROUP_PATTERNS: tuple[re.Pattern, ...] = (
    _c(r"(?P<value>control\s+group|blank\s+(?:test|sample|group)|treatment\s+group\s*[0-9A-Za-z]?)"),
    _c(r"(?P<value>(?:试验组|对照组|处理组|空白组|加标组)(?:\s*[0-9一二三四五六七]{1,3})?)"),
)
# A sample can also be defined by the condition that made it, e.g. "pyrolysed at
# 300 / 600 degrees Celsius". Splitting on it is only allowed when exactly one
# such condition is named in the clause.
CONDITION_GROUP_PATTERNS: tuple[re.Pattern, ...] = (
    _c(rf"(?:pyrolys\w*|carboni[sz]\w*|produced|prepared)\s+(?:at|to)\s+{_TEMP_VALUE}"),
    _c(rf"(?:在|于)\s*{_TEMP_VALUE}\s*(?=[^。；]*?(?:热解|炭化|煅烧|制备))"),
)

# --- stage inference from the facts themselves -------------------------------
# Sentences often state a parameter without naming the stage ("Adsorbent dose
# was 0.5 g..."). Which stage a *standard field name* belongs to is a property of
# our own table, not a claim about the paper, so it is safe to use for grouping:
# it only decides which card a value shows up on, never what gets recorded.
STAGE_BY_FIELD: dict[str, str] = {
    "pyrolysis_temperature": "preparation",
    "pyrolysis_time": "preparation",
    "atmosphere": "preparation",
    "particle_size": "preparation",
    "temperature": "adsorption_test",
    "shaking_speed": "adsorption_test",
    "adsorbent_dose": "adsorption_test",
    "solution_volume": "adsorption_test",
    "initial_concentration": "adsorption_test",
    "ph": "adsorption_test",
    "contact_time": "adsorption_test",
    "cycle_number": "regeneration",
    "measurement_error": "adsorption_test",
    "equilibrium_capacity": "adsorption_test",
    "removal_efficiency": "adsorption_test",
    "coefficient_of_determination": "adsorption_test",
    "rate_constant": "adsorption_test",
    "retained_capacity": "regeneration",
    "removal_performance": "adsorption_test",
    "kinetic_model": "adsorption_test",
    "isotherm_model": "adsorption_test",
    "diffusion_model": "adsorption_test",
    "batch_experiment": "adsorption_test",
    "ph_adjustment": "adsorption_test",
    "pyrolysis": "preparation",
    "sieving": "preparation",
    "characterisation_technique": "characterisation",
    "regeneration_method": "regeneration",
    "material": "preparation",
}

CLAUSE_SPLIT_RE = re.compile(r"(?<=[,，;；])\s*|\s+(?:and|while|whereas|但|而)\s+(?=[a-z一-鿿])")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")


def split_sentences(text: str) -> list[str]:
    """Sentences of one fragment; each is still a verbatim substring."""

    parts = [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def split_clauses(sentence: str) -> list[str]:
    """Clause pieces of a sentence, used when a sentence names several samples."""

    parts = [part.strip(" ,，;；") for part in CLAUSE_SPLIT_RE.split(sentence)]
    parts = [part for part in parts if part]
    if len(parts) <= 1:
        return [sentence]
    return parts


def standardize(phrase: str) -> str:
    """Contract-style snake_case field name from the paper's own wording."""

    cleaned = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "_", phrase.strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "unnamed"


def stage_of(text: str) -> tuple[str, str] | None:
    """Internal stage key plus the paper's own words that named the stage.

    The stage with the most cue matches wins, so a sentence that says both
    "batch adsorption experiments" and "pyrolysis temperatures" is filed under
    the experiment it describes rather than under whichever cue happens to be
    listed first in the table.
    """

    scores: list[tuple[tuple[int, int, int], str, str]] = []
    for priority, (key, pattern) in enumerate(STAGE_RULES):
        matches = list(pattern.finditer(text))
        if not matches:
            continue
        longest = max(matches, key=lambda match: len(match.group(0)))
        label = normalize_space(longest.group(0)).strip(" .;:")
        scores.append(((len(matches), len(label), -priority), key, label))
    if not scores:
        return None
    winner = max(scores)[0]
    for score, key, label in scores:
        if score == winner:
            return key, label
    return None


def code_definitions(text: str) -> list[str]:
    """Sample codes the paper defines in this clause, verbatim."""

    codes: list[str] = []
    for pattern in CODE_DEFINITION_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        for token in re.split(r"[,、]|(?:\s+and\s+)|(?:\s*/\s*)|与|和", match.group("codes")):
            token = token.strip(" .;:()（）")
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9\-]{1,15}", token) and token not in codes:
                codes.append(token)
    return codes


def codes_mentioned(text: str, codes: list[str]) -> list[str]:
    return [
        code
        for code in codes
        if re.search(rf"(?<![0-9A-Za-z\-]){re.escape(code)}(?![0-9A-Za-z\-])", text)
    ]


def named_group(text: str) -> str | None:
    for pattern in NAMED_GROUP_PATTERNS:
        match = pattern.search(text)
        if match:
            return re.sub(r"\s+", " ", match.group("value")).strip()
    return None


def condition_groups(text: str) -> list[str]:
    """Condition phrasings that tie this clause to one specific sample."""

    out: list[str] = []
    for pattern in CONDITION_GROUP_PATTERNS:
        for match in pattern.finditer(text):
            value = re.sub(r"\s+", " ", match.group("value")).strip()
            if value and value not in out:
                out.append(value)
    return out


def limitation_marker(text: str) -> re.Pattern | None:
    for pattern in LIMITATION_PATTERNS:
        if pattern.search(text):
            return pattern
    return None


def _trim_phrase(value: str) -> str:
    """Drop trailing function words, keeping the phrase a verbatim substring."""

    words = value.split(" ")
    while len(words) > 1 and words[-1].lower().strip("-.,;:") in _PHRASE_STOP:
        words.pop()
    return " ".join(words).strip(" .,;:，、")


def object_candidates(text: str) -> list[str]:
    out: list[str] = []
    for pattern in OBJECT_PATTERNS:
        for match in pattern.finditer(text):
            value = trim_phrase(match.group("value"))
            if len(value) < 3:
                continue
            if value.lower() not in [item.lower() for item in out]:
                out.append(value)
    return out
