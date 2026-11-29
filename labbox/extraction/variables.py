"""Variable roles read from the paper's own experimental design (task 3.6).

A variable only gets `independent` / `dependent` / `control` when the sentence
states the design that supports it: "effects of X on Y", "X was varied",
"考察 A 与 B 对 C 的影响", "kept constant", "对照组". A parameter that is merely
mentioned as measured goes to `other` with `needs_review`, because the fragment
does not tell us what the authors changed and what they recorded — and guessing
that would be domain knowledge, not evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..parsing.models import ReviewStatus
from .rules import standardize, trim_phrase
from .values import normalize_space

# Number-ish words: used only to say "this variable was reported with numbers".
_NUMERIC_HINT = re.compile(
    r"(?:temperature|concentration|dose|amount|time|speed|ratio|volume|ph|power|mass|size"
    r"|p[hs]\b)|温度|浓度|投加量|时间|转速|比例|体积|用量|目|孔径",
    re.IGNORECASE,
)
_LIST_SPLIT_RE = re.compile(r",|、|和|与| and | or |(?:以及)")

_INDEPENDENT_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(
        r"(?P<phrase>[a-z][a-z0-9 \-]{2,60}?)\s+(?:was|were)\s+"
        r"(?:varied|ranged|adjusted|changed|increased|systematically|selected)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"different\s+(?P<phrase>[a-z0-9][a-z0-9 \-]{2,60}?)\s+(?:were|was)\s+"
        r"(?:tested|studied|prepared|compared|evaluated|used|investigated)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:考察|研究|评估|比较)\s*(?P<phrase>[^，。；、对]{2,40}?)\s*(?:对|对于)",
    ),
    re.compile(
        r"(?:考察|研究|评估|比较)\s*(?P<phrase>[^，。；、对]{2,40}?)\s*(?:影响|效果)",
    ),
    re.compile(
        r"(?:改变|调节|控制)\s+(?P<phrase>[a-z0-9 \-]{2,40}?)\s+(?:来|以|to)\b",
        re.IGNORECASE,
    ),
)

_DEPENDENT_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(
        r"(?:to\s+)?(?:evaluate|assess|determine|investigate|measure|study|studied|report)\s+"
        r"(?P<phrase>[a-z][a-z0-9 \-]{2,60}?)(?:\s+(?:by|of|in|under|with|as|for|on|within|at)\b|[.,;]|\s*$)",
        re.IGNORECASE,
    ),
    re.compile(r"(?:测定|评价|计算|得到|测量)\s*(?P<phrase>[^，。；、的]{2,30}?)的?(?:值|数据|结果)?"),
    re.compile(
        r"(?P<phrase>[^，。；、\s]{2,24}?(?:去除率|吸附量|效率|容量|回收率|降解率))"
        r"\s*(?:达到|为|是|最高|平均)"
    ),
    re.compile(
        r"对\s*(?P<phrase>[^，。；、的]{2,24}?(?:去除率|吸附量|效率|容量|回收率|降解率))"
        r"(?:的影响|的影响|达到|为)"
    ),
    re.compile(
        r"(?P<phrase>[a-z][a-z0-9 \-]{2,60}?)\s+(?:was|were)\s+"
        r"(?:calculated|obtained|found to be|expressed as)\b",
        re.IGNORECASE,
    ),
)

_CONTROL_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(
        r"(?P<phrase>[a-z][a-z0-9 \-]{2,60}?)\s+(?:was|were)\s+"
        r"(?:kept|maintained|held)\s+(?:constant|fixed|unchanged|at)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?P<phrase>control\s+group|blank\s+(?:test|sample|group))\b", re.IGNORECASE),
    re.compile(r"(?P<phrase>(?:试验组|对照组|空白组|处理组)(?:\s*[0-9一二三四五六七]{1,3})?[^，。；]{0,24})"),
    re.compile(r"所有\s*(?P<phrase>[^，。；]{2,30}?)\s*(?:均|都)\s*(?:保持|固定|相同|一致)"),
)

# Measured but not placed in the design by the fragment itself.
_OTHER_PATTERNS: tuple[re.Pattern, ...] = (
    re.compile(
        r"(?P<phrase>[a-z][a-z0-9 \-]{2,60}?)\s+(?:was|were)\s+"
        r"(?:measured|recorded|monitored|analysed|analyzed|logged|checked)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?P<phrase>[^，。；、\s]{2,20}?)(?:的)?(?:测定|监测|记录)"),
)

_EFFECT_RE = re.compile(
    r"(?:effects?|influence|impacts?|effect)\s+of\s+(?P<a>[^.;]+?)\s+on\s+(?P<b>[^.;]+?)"
    r"(?:[.;,]|\s*$|:\s)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VariableHit:
    """A variable the fragment itself places in the experimental design."""

    name: str
    raw: str
    role: str
    review_status: str
    reason: str | None = None


def variable_hits(text: str) -> list[VariableHit]:
    """Every variable statement in one clause, with its evidence-backed role."""

    text = normalize_space(text)
    if not text:
        return []
    out: list[VariableHit] = []
    seen: set[tuple[str, str]] = set()

    def add(phrase: str | None, role: str, reason: str | None = None) -> None:
        for piece in _split_list(phrase or ""):
            piece = trim_phrase(piece)
            key = (piece.lower(), role)
            if not piece or key in seen or len(piece) < 3:
                continue
            seen.add(key)
            out.append(
                VariableHit(
                    name=standardize(piece),
                    raw=piece,
                    role=role,
                    review_status=(
                        ReviewStatus.NEEDS_REVIEW.value
                        if role == "other" or reason
                        else ReviewStatus.PENDING.value
                    ),
                    reason=reason,
                )
            )

    effect = _EFFECT_RE.search(text)
    if effect:
        add(effect.group("a"), "independent")
        add(effect.group("b"), "dependent")
    for patterns, role in (
        (_INDEPENDENT_PATTERNS, "independent"),
        (_DEPENDENT_PATTERNS, "dependent"),
        (_CONTROL_PATTERNS, "control"),
    ):
        for pattern in patterns:
            for match in pattern.finditer(text):
                add(match.group("phrase"), role)

    for pattern in _OTHER_PATTERNS:
        for match in pattern.finditer(text):
            add(match.group("phrase"), "other", "片段只说明该参数被测定，未说明是自变量还是因变量")

    return out


def data_type_for(hit: VariableHit, numeric_evidence_names: set[str]) -> str | None:
    """`number` only when the paper reports numbers for that variable."""

    if hit.name in numeric_evidence_names or _NUMERIC_HINT.search(hit.raw):
        return "number"
    return None


def _split_list(phrase: str) -> list[str]:
    parts = [part.strip(" .,;:()（）的") for part in _LIST_SPLIT_RE.split(phrase) if part.strip()]
    parts = [part for part in parts if len(part) >= 3]
    return parts if parts else ([normalize_space(phrase)] if phrase else [])
