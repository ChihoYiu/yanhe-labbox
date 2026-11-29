"""The grounding gate: nothing enters an answer until it matches its citation.

Two separate questions get answered here, and the difference matters:

*May this source be evidence at all?* — it came back from the box's retrieval for
this question, its query coverage clears `GroundingSettings.min_query_coverage`, and
it re-resolves inside this `box_id` from the store that owns it. A weak hit stays
out: it is never handed to the model as material to dress up.

*Does this sentence stand on the citations next to it?* — the quote is verbatim
source text, every significant number appears in a cited source (not merely in the
box), the sentence's wording overlaps the cited text, a 综合归纳 cites two or more
sources, and a 建议 does not use conclusion vocabulary.

All of it is measured against the resolved store text, never against the retrieval
hit's copy, so a stale or hand-edited index cannot smuggle in a quote.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from labbox.parsing.search import QUERY_STOPWORDS as _STOPWORDS
from labbox.parsing.search import tokenize

from .client import AnswerDraft, ClaimDraft
from .errors import (
    ANSWER_EVIDENCE_OUT_OF_BOX,
    CITATION_EVIDENCE_UNKNOWN,
    CITATION_QUOTE_NOT_IN_SOURCE,
    CLAIM_CONTRADICTS_CITATION,
    CLAIM_KIND_SOURCE_MISMATCH,
    CLAIM_NOT_GROUNDED,
    CLAIM_NUMBER_UNSUPPORTED,
    DROP_NO_RESOLVER,
    DROP_OUT_OF_BOX,
    DROP_WEAK_RELEVANCE,
    SOURCE_RESOLVER_MISSING,
    SYNTHESIS_NEEDS_SOURCES,
    SUGGESTION_MASKED_AS_FACT,
    drop_reason_message,
    message_for,
)
from .models import (
    KIND_BOX_RECORD,
    KIND_PAPER_FACT,
    KIND_SUGGESTION,
    KIND_SYNTHESIS,
    SOURCE_EXPERIMENT,
    AnswerClaim,
    Citation,
    ConflictReport,
    ConflictValue,
    DroppedItem,
    SourceRef,
    VerificationReport,
)
from .sources import ResolvedSource, RetrievedSource, SourceResolver, resolver_for

# Shared with retrieval scoring so a definitional question is not diluted by
# Chinese interrogatives or English function words.

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff]")
_DIGIT_RE = re.compile(r"\d+(?:[.,]\d+)*")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.。!?！？;；])\s+")
_NUMBER_TOLERANCE = 1e-9

# Value-then-unit. The unit is required, so a bare integer in prose is not mistaken
# for a reported measurement; the lookahead stops `g` from matching inside `gram`.
_MEASURE_RE = re.compile(
    r"(?P<value>\d+(?:[.,]\d+)?)\s*"
    r"(?P<unit>mg/g|mg/l|g/l|µg/l|ug/l|kg/ha|t/ha|%|°c|℃|ppm|rpm|rev/min|ml/l|"
    r"ml|mg|kg|mmol|µm|um|nm|min|hour|hours|h|d|k|l|g|ph)(?![A-Za-z])",
    re.IGNORECASE,
)
_PREFIX_UNIT_RE = re.compile(
    r"(?P<unit>pH|温度|浓度|投加量|初始浓度)\s*(?:=|:|约|为|of)?\s*(?P<value>\d+(?:[.,]\d+)?)"
)

# Vocabulary that would turn a 建议 into a claimed paper conclusion.
_CONCLUSION_PHRASES = (
    # A suggestion may propose a next step; it may not report what the literature
    # has established. These are the words that turn advice into an attested finding.
    "证明",
    "证实",
    "表明",
    "显示",
    "说明",
    "最佳",
    "最优",
    "最有效",
    "公认",
    "一致认",
    "proves",
    "demonstrates",
    "established",
    "studies show",
    "is the best",
    "the paper concludes",
)

CONFLICT_WARNING = "检索到的资料在同一指标上的报告不一致，已按来源分别呈现，未判断哪一份更正确。"


@dataclass
class GroundingSettings:
    """Thresholds for the gate, all overridable per request."""

    max_claims: int = 8
    min_query_coverage: float = 0.34
    min_matched_terms_without_phrase: int = 2
    min_claim_term_coverage: float = 0.5
    min_synthesis_term_coverage: float = 0.45
    max_quote_chars: int = 400
    max_grounding_retries: int = 1
    topic_window: int = 60


@dataclass
class GateResult:
    """What retrieval returned, split into evidence and near-misses."""

    usable: list[RetrievedSource] = field(default_factory=list)
    dropped: list[DroppedItem] = field(default_factory=list)


@dataclass
class VerifiedAnswer:
    """What survived the gate, plus the audit trail of what did not."""

    claims: list[AnswerClaim] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    conflicts: list[ConflictReport] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)
    verification: VerificationReport = field(default_factory=VerificationReport)
    needs_retry: bool = False

    @property
    def has_evidence(self) -> bool:
        return bool(self.citations)

    @property
    def has_factual_grounding(self) -> bool:
        """At least one 论文事实／综合归纳 survived.

        A draft left with only 建议 proves nothing about the box's contents, so the
        service still has to state that no sufficient evidence was found.
        """

        return any(claim.kind != KIND_SUGGESTION for claim in self.claims)

    def feedback(self) -> str:
        """Why the previous draft was intercepted — model-facing, not user-facing."""

        lines = [
            f"{item.subject}｜{item.message}｜{item.detail.get('claim', '')}"
            for item in self.verification.claims_rejected
        ][:8]
        if not lines:
            lines = ["上一稿未通过依据校验：可能引用了检索之外的资料，或改写了原文。"]
        hint = ""
        if any(
            item.reason == CLAIM_KIND_SOURCE_MISMATCH
            for item in self.verification.claims_rejected
        ):
            hint = "\n笔记等非论文资料只能标记为 box_record；论文事实必须引用论文片段。"
        return (
            "上一稿被拦截。只使用所列资料，把每个事实和数值写成紧跟引用的句子，"
            "引用文字必须逐字来自资料原文；没有依据的部分请明确说明未找到依据，不要补全。\n"
            + "\n".join(lines)[:1200]
            + hint
        )


# --- folding and matching ---------------------------------------------------


def compact(text: str) -> str:
    """Case-folded, width-normalised, whitespace-collapsed text for substring tests.

    Line breaks inside a PDF paragraph are layout, not content, so a quote that
    rewraps the source stays matchable. Rewording never is.
    """

    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """`compact(text)` plus, for each folded character, its offset in the original."""

    folded: list[str] = []
    origins: list[int] = []
    pending_space = False
    for index, char in enumerate(text):
        if char.isspace():
            pending_space = True
            continue
        if pending_space and folded:
            folded.append(" ")
            origins.append(index)
            pending_space = False
        for piece in unicodedata.normalize("NFKC", char).casefold():
            folded.append(piece)
            origins.append(index)
    return "".join(folded), origins


def verbatim_quote(source_text: str, candidate: str) -> str | None:
    """The slice of `source_text` that `candidate` quotes, or `None`.

    The characters handed back are the source's own — capitalisation, units and
    punctuation included — because a citation the reader can highlight in the paper
    is the whole point of `quote`. A reworded candidate matches nothing and dies.
    """

    candidate = (candidate or "").strip()
    if not candidate or not source_text:
        return None
    needle = compact(candidate)
    if len(needle) < 4:
        return None
    folded, origins = _fold_with_map(source_text)
    position = folded.find(needle)
    if position < 0:
        return None
    start = origins[position]
    end = origins[min(position + len(needle) - 1, len(origins) - 1)] + 1
    for window in (0, 1, 2):
        sliced = source_text[max(0, start - window) : min(len(source_text), end + window)].strip()
        if compact(sliced) == needle:
            return sliced
    return None


def content_tokens(text: str) -> set[str]:
    """Topical tokens: stop words, bare digits and one-letter latin noise removed."""

    out: set[str] = set()
    for token in tokenize(text):
        if token in _STOPWORDS or token.isdigit():
            continue
        if len(token) == 1 and token.isascii() and token.isalpha():
            continue
        out.add(token)
    return out


def is_cjk_heavy(text: str) -> bool:
    return len(_CJK_RE.findall(text)) > 3


def _as_number(token: str) -> float | None:
    try:
        return float(token.replace(",", ""))
    except ValueError:
        return None


def _same_number(left: str, right: str) -> bool:
    """`1,200` and `1200` and `1.2` are one number; `1.200` and `1.20` too."""

    a, b = _as_number(left), _as_number(right)
    if a is None or b is None:
        return compact(left) == compact(right)
    return abs(a - b) <= _NUMBER_TOLERANCE


def measures_in(text: str) -> list[tuple[str, str | None]]:
    """`(value, unit)` pairs a text states; units are lowercased, `None` if absent."""

    out: list[tuple[str, str | None]] = [
        (match.group("value"), (match.group("unit") or "").lower() or None)
        for match in _MEASURE_RE.finditer(text)
    ]
    out.extend(
        (match.group("value"), match.group("unit").lower())
        for match in _PREFIX_UNIT_RE.finditer(text)
    )
    return out


def numbers_in(text: str) -> set[str]:
    out: set[str] = set()
    for token in _DIGIT_RE.findall(text):
        out.add(token)
        out.add(token.replace(",", ""))
    return out


def significant_numbers(text: str) -> set[str]:
    """Numbers a claim has to be able to cite.

    A bare single-digit integer ("2 组", "3 步") is prose counting, not a reported
    measurement, so it is exempt; decimals, larger values and anything carrying a
    unit must come out of the cited source.
    """

    out: set[str] = {value for value, _unit in measures_in(text)}
    for token in _DIGIT_RE.findall(text):
        number = _as_number(token)
        if number is None:
            continue
        if "." in token or "," in token or abs(number) >= 10:
            out.add(token)
    return out


def _number_grounded(value: str, evidence_text: str) -> bool:
    if value in numbers_in(evidence_text):
        return True
    return any(_same_number(value, other) for other in _DIGIT_RE.findall(evidence_text))


def _clamp(text: str, limit: int) -> str:
    """Cut at a sentence end, so a shortened quote stays a verbatim substring."""

    if len(text) <= limit:
        return text
    window = text[:limit]
    for stop in ("。", ". ", "；", "; ", "."):
        position = window.rfind(stop)
        if position > limit // 2:
            return text[: position + 1].strip()
    return window.strip()


def split_sentences(text: str) -> list[str]:
    out = [item.strip() for item in _SENTENCE_SPLIT_RE.split(text) if item.strip()]
    return out or [text.strip()]


def sentence_with(text: str, value: str, *, limit: int) -> str:
    """The sentence of the source that states `value`, verbatim.

    Conflict sides are presented in the paper's own words, so this is what composes
    each side of a disagreement without a single character of paraphrase.
    """

    sentences = split_sentences(text)
    for sentence in sentences:
        if value and value in sentence:
            return _clamp(sentence, limit)
    for sentence in sentences:
        if any(_same_number(value, other) for other in _DIGIT_RE.findall(sentence)):
            return _clamp(sentence, limit)
    return _clamp(sentences[0], limit)


def best_quote(source_text: str, claim_text: str, settings: GroundingSettings) -> str:
    """The source sentence a claim was read out of, chosen by token overlap.

    Used when the client supplies no quote: the result is a literal slice of the
    source, so the citation is verbatim by construction — the only way a
    machine-composed answer can promise a walk-back.
    """

    claim_tokens = content_tokens(claim_text)
    sentences = split_sentences(source_text)
    ranked = sorted(
        (
            (len(claim_tokens & content_tokens(sentence)), index, sentence)
            for index, sentence in enumerate(sentences)
        ),
        key=lambda item: (-item[0], item[1]),
    )
    best = ranked[0]
    return _clamp(best[2] if best[0] > 0 else sentences[0], settings.max_quote_chars)


# --- the source gate --------------------------------------------------------


def gate_sources(
    sources: Sequence[RetrievedSource],
    *,
    box_id: str,
    query: str,
    settings: GroundingSettings | None = None,
) -> GateResult:
    """Keep the hits that address the question and belong to this box; refuse the rest.

    The box check is first and it is on the tag the provider put on the material, not
    on whatever a resolver later answers: this is the list that goes into the prompt,
    so one mislabelled candidate would otherwise reach the model before any citation
    rule could catch it.

    Coverage is measured from the provider's own `matched_terms`, so a paragraph
    that matched one incidental word cannot become evidence for the whole answer.
    """

    settings = settings or GroundingSettings()
    wanted_all = set(tokenize(query))
    wanted_content = content_tokens(query)
    result = GateResult()
    seen: set[tuple[str, str]] = set()
    for source in sources:
        key = source.citation_key
        if key in seen:
            continue
        seen.add(key)
        if source.box_id != box_id:
            result.dropped.append(
                _dropped_source(
                    source,
                    DROP_OUT_OF_BOX,
                    "检索结果标注属于其他课题盒子",
                    detail={"code": ANSWER_EVIDENCE_OUT_OF_BOX, "recorded_box_id": source.box_id},
                )
            )
            continue
        if not source.text.strip():
            result.dropped.append(_dropped_source(source, DROP_WEAK_RELEVANCE, "空片段"))
            continue
        matched = {token for token in source.matched_terms if not wanted_all or token in wanted_all}
        matched_content = wanted_content & matched
        coverage = (
            len(matched_content) / len(wanted_content) if wanted_content else 1.0
        )
        meaningful = len(matched_content)
        phrase_hit = len(query.split()) > 1 and compact(query) in compact(source.text)
        required = min(settings.min_matched_terms_without_phrase, len(wanted_content))
        weak = (
            coverage < settings.min_query_coverage
            and not phrase_hit
            and meaningful < required
        )
        if weak:
            result.dropped.append(
                _dropped_source(
                    source,
                    DROP_WEAK_RELEVANCE,
                    "命中过弱，未作为依据",
                    detail={
                        "query_coverage": round(coverage, 3),
                        "matched_terms": len(matched),
                        "threshold": settings.min_query_coverage,
                    },
                )
            )
            continue
        result.usable.append(source)
    return result


def _dropped_source(
    source: RetrievedSource,
    reason: str,
    subject: str,
    *,
    detail: dict[str, object] | None = None,
) -> DroppedItem:
    return DroppedItem(
        subject=subject,
        reason=reason,
        message=drop_reason_message(reason),
        evidence_id=source.source_id,
        detail={"source_type": source.source_type, "score": source.score, **(detail or {})},
    )


# --- the draft gate ---------------------------------------------------------


@dataclass
class _Gate:
    """Bookkeeping for one `verify_draft` run.

    Passing the audit lists in a small object keeps the per-claim helpers readable
    and makes it impossible for a refusal to be dropped on the floor: every rejection
    lands in `dropped` or `rejected`, and `rejected` alone is what justifies asking
    the model for another draft.
    """

    box_id: str
    settings: GroundingSettings
    resolvers: list[SourceResolver] = field(default_factory=list)
    resolved: dict[tuple[str, str], ResolvedSource | None] = field(default_factory=dict)
    # Keys the stores could not place inside this box — so a claim citing one is a box
    # violation, not merely an id the retrieval never handed out.
    outside: set[tuple[str, str]] = field(default_factory=set)
    dropped: list[DroppedItem] = field(default_factory=list)
    rejected: list[DroppedItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def resolve(self, source: RetrievedSource) -> ResolvedSource | None:
        key = source.citation_key
        if key in self.resolved:
            return self.resolved[key]
        resolver = resolver_for(source.source_type, self.resolvers)
        if resolver is None:
            self.dropped.append(
                _dropped_source(
                    source,
                    DROP_NO_RESOLVER,
                    "来源类型不可回查",
                    detail={"code": SOURCE_RESOLVER_MISSING},
                )
            )
            self.resolved[key] = None
            return None
        span = resolver.resolve(source.source_id, box_id=self.box_id)
        if span is None:
            self.outside.add(key)
            self.dropped.append(
                _dropped_source(
                    source,
                    DROP_OUT_OF_BOX,
                    "来源不属于当前课题盒子",
                    detail={"code": ANSWER_EVIDENCE_OUT_OF_BOX},
                )
            )
        elif span.box_id != self.box_id:
            self.outside.add(key)
            self.dropped.append(
                _dropped_source(
                    source,
                    DROP_OUT_OF_BOX,
                    "索引记录的盒子归属不一致",
                    detail={"code": ANSWER_EVIDENCE_OUT_OF_BOX, "span_box_id": span.box_id},
                )
            )
            span = None
        self.resolved[key] = span
        return span

    def is_outside(self, evidence_id: str) -> bool:
        return any(source_id == evidence_id for _source_type, source_id in self.outside)

    def reject_claim(self, draft: ClaimDraft, code: str, subject: str, **detail: object) -> None:
        self.rejected.append(
            DroppedItem(
                subject=subject,
                reason=code,
                message=message_for(code),
                evidence_id=draft.evidence_ids[0] if draft.evidence_ids else None,
                detail={"claim": (draft.text or "").strip()[:80], **detail},
            )
        )


def verify_draft(
    draft: AnswerDraft,
    gate: GateResult,
    resolvers: Iterable[SourceResolver],
    *,
    box_id: str,
    query: str,
    settings: GroundingSettings | None = None,
    retry_used: bool = False,
) -> VerifiedAnswer:
    """Filter a model draft down to what its own citations can prove.

    Refusals are counted, not hidden, so an answer that kept one of five claims
    reads differently from one that kept five — and a `failed` grounding record
    carries the reason instead of a quiet empty success.
    """

    settings = settings or GroundingSettings()
    state = _Gate(box_id=box_id, settings=settings, resolvers=list(resolvers))
    state.dropped.extend(gate.dropped)

    pairs: list[tuple[RetrievedSource, ResolvedSource]] = []
    for source in gate.usable:
        span = state.resolve(source)
        if span is not None:
            pairs.append((source, span))
    by_id: dict[str, tuple[RetrievedSource, ResolvedSource]] = {
        source.source_id: (source, span) for source, span in pairs
    }

    conflicts = detect_conflicts(pairs, query=query, settings=settings)
    disagreements = _ConflictIndex.of(conflicts)

    kept: list[AnswerClaim] = []
    triples_per_claim: list[list[tuple[str, str, str]]] = []
    for claim_draft in draft.claims[: settings.max_claims]:
        outcome = _verify_claim(state, claim_draft, by_id, disagreements=disagreements)
        if outcome is None:
            continue
        claim, triples = outcome
        kept.append(claim)
        triples_per_claim.append(triples)

    _present_conflicts(state, kept, triples_per_claim, conflicts, by_id)

    citations, index_of = _build_citations(kept, triples_per_claim, by_id, settings)
    for position, claim in enumerate(kept):
        claim.citation_indexes = [
            index_of[key] for key in triples_per_claim[position] if key in index_of
        ]

    verification = VerificationReport(
        retrieved_sources=len(gate.usable) + len(gate.dropped),
        usable_sources=len(pairs),
        claims_proposed=len(draft.claims),
        claims_kept=len(kept),
        claims_rejected=state.rejected,
        citations_dropped=state.dropped,
        notes=state.notes,
        retry_used=retry_used,
    )
    result = VerifiedAnswer(
        claims=kept,
        citations=citations,
        conflicts=conflicts,
        unanswered=list(draft.unanswered),
        verification=verification,
    )
    result.needs_retry = bool(draft.claims) and (not kept or bool(state.rejected))
    return result


def _verify_claim(
    state: _Gate,
    draft: ClaimDraft,
    by_id: dict[str, tuple[RetrievedSource, ResolvedSource]],
    *,
    disagreements: "_ConflictIndex",
) -> tuple[AnswerClaim, list[tuple[str, str, str]]] | None:
    """Check one sentence against the sources it cites, or refuse it."""

    text = (draft.text or "").strip()
    if not text:
        return None
    kind = draft.kind

    if kind == KIND_SUGGESTION and _is_masquerading(text):
        state.reject_claim(draft, SUGGESTION_MASKED_AS_FACT, "建议写成了论文结论")
        return None
    if kind == KIND_SUGGESTION and not draft.evidence_ids:
        # Advice that cites nothing is allowed — rule 5 only asks for a citation when
        # the suggestion comes out of the box's material. It is kept exactly because
        # the 【建议】 label tells the reader it is a next step, not a finding, so a
        # proposed temperature has no source to be checked against.
        return AnswerClaim(kind=kind, text=text, evidence_ids=[]), []
    if not draft.evidence_ids:
        state.reject_claim(draft, CLAIM_NOT_GROUNDED, "该说法没有引用任何资料")
        return None

    cited: list[tuple[RetrievedSource, ResolvedSource]] = []
    for evidence_id in draft.evidence_ids:
        pair = by_id.get(evidence_id)
        if pair is None:
            if state.is_outside(evidence_id):
                state.reject_claim(
                    draft,
                    ANSWER_EVIDENCE_OUT_OF_BOX,
                    "引用属于其他课题盒子",
                    evidence_id=evidence_id,
                )
            else:
                state.reject_claim(
                    draft,
                    CITATION_EVIDENCE_UNKNOWN,
                    "引用不在本次检索结果中",
                    evidence_id=evidence_id,
                )
            return None
        source, span = pair
        if source.box_id != state.box_id or span.box_id != state.box_id:
            state.reject_claim(
                draft,
                ANSWER_EVIDENCE_OUT_OF_BOX,
                "引用属于其他课题盒子",
                evidence_id=evidence_id,
            )
            return None
        cited.append(pair)

    # Section 5A of the contract: a note is not paper evidence, so the label has to
    # match what the citations actually are. A 论文事实 resting on a note would tell
    # the reader a paper said something it never said; a 盒内记录 that also quotes a
    # paper is a 综合归纳 dressed as something smaller.
    paper_backed = sum(1 for _source, span in cited if span.paper_id)
    if kind == KIND_PAPER_FACT and not paper_backed:
        state.reject_claim(
            draft,
            CLAIM_KIND_SOURCE_MISMATCH,
            "论文事实没有引用论文依据",
            cited_types=[source.source_type for source, _span in cited],
        )
        return None
    if kind == KIND_BOX_RECORD and paper_backed:
        state.reject_claim(
            draft,
            CLAIM_KIND_SOURCE_MISMATCH,
            "盒内记录引用了论文依据",
            cited_types=[source.source_type for source, _span in cited],
        )
        return None

    if kind == KIND_SYNTHESIS:
        distinct = {(span.source_type, span.paper_id or span.source_id) for _s, span in cited}
        if len(distinct) < 2:
            state.reject_claim(
                draft, SYNTHESIS_NEEDS_SOURCES, "归纳类说法只有一个来源", sources=len(distinct)
            )
            return None

    if not _grounded(state, draft, text, kind, cited):
        return None
    if _contradicts_cited_source(state, draft, text, cited, disagreements):
        return None

    triples: list[tuple[str, str, str]] = []
    for position, (source, span) in enumerate(cited):
        wanted = draft.quotes[position] if position < len(draft.quotes) else None
        if wanted:
            quote = verbatim_quote(span.text, wanted)
            if quote is None:
                state.reject_claim(
                    draft,
                    CITATION_QUOTE_NOT_IN_SOURCE,
                    "引用文字不在原文片段中",
                    candidate=wanted[:60],
                )
                return None
        else:
            quote = best_quote(span.text, text, state.settings)
        triples.append((span.source_type, source.source_id, quote))

    return AnswerClaim(kind=kind, text=text, evidence_ids=list(draft.evidence_ids)), triples


def _is_masquerading(text: str) -> bool:
    lowered = compact(text)
    return any(compact(phrase) in lowered for phrase in _CONCLUSION_PHRASES)


def _grounded(
    state: _Gate,
    draft: ClaimDraft,
    text: str,
    kind: str,
    cited: Sequence[tuple[RetrievedSource, ResolvedSource]],
) -> bool:
    """Numbers first, then wording: both must trace back to the cited sources."""

    evidence = "\n".join(span.text for _source, span in cited)
    missing = sorted(
        value for value in significant_numbers(text) if not _number_grounded(value, evidence)
    )
    if missing:
        state.reject_claim(
            draft,
            CLAIM_NUMBER_UNSUPPORTED,
            "数值在所引用原文中找不到",
            values=missing[:5],
        )
        return False

    claim_tokens = content_tokens(text)
    if not claim_tokens:
        return True
    coverage = len(claim_tokens & content_tokens(evidence)) / len(claim_tokens)
    threshold = (
        state.settings.min_synthesis_term_coverage
        if kind == KIND_SYNTHESIS
        else state.settings.min_claim_term_coverage
    )
    if coverage >= threshold:
        return True

    # A Chinese sentence over English source text cannot be word-matched at all;
    # the numbers above and the verbatim quote below are what a reader can still
    # check, so the claim stays and the limitation is recorded instead of hidden.
    cross_language = is_cjk_heavy(text) and not any(is_cjk_heavy(span.text) for _s, span in cited)
    if cross_language:
        state.notes.append(
            "跨语言核对说明：回答语言与原文不同，词面一致性无法自动比对，"
            "本次只核对了数值与逐字引用。"
        )
        return True

    state.reject_claim(
        draft,
        CLAIM_NOT_GROUNDED,
        "说法在所引原文中依据不足",
        term_coverage=round(coverage, 3),
        threshold=threshold,
    )
    return False


@dataclass
class _ConflictIndex:
    """Which values each side of a disagreement may state.

    Built from `detect_conflicts`, so "in conflict" is one decision made in one
    place: a source is only held to its own numbers when another source really does
    report a different figure for the same measure.
    """

    own: dict[str, set[str]] = field(default_factory=dict)
    foreign: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def of(cls, conflicts: Sequence[ConflictReport]) -> "_ConflictIndex":
        index = cls()
        for conflict in conflicts:
            for side in conflict.values:
                index.own.setdefault(side.evidence_id, set()).add(side.value)
                others = index.foreign.setdefault(side.evidence_id, set())
                others.update(
                    other.value for other in conflict.values if other.evidence_id != side.evidence_id
                )
        return index


def _contradicts_cited_source(
    state: _Gate,
    draft: ClaimDraft,
    text: str,
    cited: Sequence[tuple[RetrievedSource, ResolvedSource]],
    disagreements: _ConflictIndex,
) -> bool:
    """Stop one paper from answering for another's measurement.

    When sources disagree on a measure, a sentence that states a value must cite a
    source reporting that value. Borrowing the other side's number while citing this
    one is precisely the mismatch this gate exists to catch. A sentence that cites
    *both* sides — which is what a 综合归纳 of a disagreement has to do — is allowed to
    state each figure, so the check runs over the union of the cited sources.
    """

    claimed = significant_numbers(text)
    if not claimed:
        return False
    allowed: set[str] = set()
    foreign: set[str] = set()
    for _source, span in cited:
        allowed |= disagreements.own.get(span.source_id, set())
        foreign |= disagreements.foreign.get(span.source_id, set())
    if not foreign:
        return False
    for value in claimed:
        if any(_same_number(value, ok) for ok in allowed):
            continue
        if any(_same_number(value, bad) for bad in foreign):
            offender = next(
                (
                    span.source_id
                    for _source, span in cited
                    if any(_same_number(value, bad) for bad in disagreements.foreign.get(span.source_id, ()))
                ),
                draft.evidence_ids[0] if draft.evidence_ids else None,
            )
            state.reject_claim(
                draft,
                CLAIM_CONTRADICTS_CITATION,
                "数值来自未引用的另一份资料",
                value=value,
                evidence_id=offender,
            )
            return True
    return False


def _present_conflicts(
    state: _Gate,
    kept: list[AnswerClaim],
    triples_per_claim: list[list[tuple[str, str, str]]],
    conflicts: Sequence[ConflictReport],
    by_id: dict[str, tuple[RetrievedSource, ResolvedSource]],
) -> None:
    """Show every side of a disagreement, even if the draft showed only one.

    The added sentences are composed from the sources' own wording, so they need no
    further grounding check: no paraphrase, no verdict, one citation per side.
    """

    for conflict in conflicts:
        if len(conflict.values) < 2:
            continue
        for value in conflict.values:
            pair = by_id.get(value.evidence_id)
            if pair is None:
                continue
            source, span = pair
            if _already_present(kept, value):
                continue
            quote = sentence_with(span.text, value.value, limit=state.settings.max_quote_chars)
            label = span.label or span.source_id[:8]
            position = span.locator or "位置未知"
            unit = f" {value.unit}" if value.unit else ""
            kept.append(
                AnswerClaim(
                    kind=KIND_PAPER_FACT,
                    text=f"{label}（{position}）报告 {value.value}{unit}：{quote}",
                    evidence_ids=[value.evidence_id],
                )
            )
            triples_per_claim.append([(span.source_type, value.evidence_id, quote)])
        state.notes.append(CONFLICT_WARNING)


def _already_present(kept: Sequence[AnswerClaim], value: ConflictValue) -> bool:
    for claim in kept:
        if value.evidence_id not in claim.evidence_ids:
            continue
        if any(_same_number(claimed, value.value) for claimed, _unit in measures_in(claim.text)):
            return True
    return False


def _build_citations(
    kept: Sequence[AnswerClaim],
    triples_per_claim: Sequence[Sequence[tuple[str, str, str]]],
    by_id: dict[str, tuple[RetrievedSource, ResolvedSource]],
    settings: GroundingSettings,
) -> tuple[list[Citation], dict[tuple[str, str, str], int]]:
    """One citation per (source, quote), numbered in order of first use.

    `quote` is part of the key, not just the source id: two sentences that lean on
    different sentences of the same paragraph get different markers, otherwise the
    second marker would point at a quote that only supports the first.
    """

    citations: list[Citation] = []
    index_of: dict[tuple[str, str, str], int] = {}
    for triples in triples_per_claim:
        for key in triples:
            if key in index_of:
                continue
            source_type, evidence_id, quote = key
            source, span = by_id[evidence_id]
            citations.append(
                Citation(
                    evidence_id=evidence_id,
                    paper_id=span.paper_id,
                    quote=_clamp(quote, settings.max_quote_chars),
                    page_start=span.page_start,
                    relevance=round(source.score, 3) if source.score is not None else None,
                    source_ref=_citation_ref(source, span),
                    section=span.section,
                    paragraph_index=(
                        span.paragraph_index
                        if span.paragraph_index is not None
                        else source.paragraph_index
                    ),
                )
            )
            index_of[key] = len(citations)
    return citations, index_of


def _citation_ref(source: RetrievedSource, span: ResolvedSource) -> SourceRef:
    """What the reader clicks: the span's own location, or the card field it came from.

    `span` is the stored record the quote was checked against, so its fields win
    wherever it has them; a note paragraph and a card field only exist on the
    retrieval side, so those come from `source`.
    """

    if source.card is not None:
        card = source.card
        return SourceRef(
            source_type=SOURCE_EXPERIMENT,
            source_id=card.experiment_info_id,
            box_id=span.box_id,
            label=card.experiment_name or span.label,
            locator=card.locator(),
        )
    return SourceRef(
        source_type=span.source_type,
        source_id=span.source_id,
        box_id=span.box_id,
        label=span.label or source.label,
        locator=span.locator or source.locator,
        url=span.url,
    )


# --- conflict detection -----------------------------------------------------


def detect_conflicts(
    pairs: Sequence[tuple[RetrievedSource, ResolvedSource]],
    *,
    query: str,
    settings: GroundingSettings | None = None,
) -> list[ConflictReport]:
    """Where two box materials report different values for the same measure.

    Grouped by unit and by the query terms near the start of the text, because two
    papers can both give a `mg/g` figure about quite different quantities. Reported,
    never resolved: the answer shows each side and the difference stays visible.
    """

    settings = settings or GroundingSettings()
    query_tokens = content_tokens(query)
    entries: list[tuple[str, str, str, RetrievedSource, ResolvedSource]] = []
    for source, span in pairs:
        topic = _topic(span, query_tokens, settings)
        if not topic:
            continue
        for value, unit in measures_in(span.text):
            if unit:
                entries.append((unit, value, topic, source, span))

    grouped: dict[tuple[str, str], list[tuple[str, RetrievedSource, ResolvedSource]]] = {}
    for unit, value, topic, source, span in entries:
        grouped.setdefault((unit, topic), []).append((value, source, span))

    out: list[ConflictReport] = []
    for (unit, topic), items in grouped.items():
        values_by_source = {(value, source.source_id) for value, source, _span in items}
        distinct_numbers = {_as_number(value) or value for value, _sid in values_by_source}
        distinct_sources = {source_id for _value, source_id in values_by_source}
        if len(distinct_numbers) < 2 or len(distinct_sources) < 2:
            continue
        sides: list[ConflictValue] = []
        for value, source, span in sorted(items, key=lambda item: _as_number(item[0]) or 0.0):
            sides.append(
                ConflictValue(
                    value=value,
                    unit=unit,
                    evidence_id=source.source_id,
                    paper_id=span.paper_id,
                    locator=span.locator,
                    quote=sentence_with(span.text, value, limit=settings.max_quote_chars),
                )
            )
        unique = _dedupe_sides(sides)
        if len({value.value for value in unique}) < 2:
            continue
        out.append(ConflictReport(metric=_metric_label(topic, unit), unit=unit, values=unique))
    out.sort(key=lambda conflict: conflict.metric)
    return out


def _dedupe_sides(sides: Sequence[ConflictValue]) -> list[ConflictValue]:
    """One entry per (source, value) pair; a span may state a figure twice."""

    out: list[ConflictValue] = []
    seen: set[tuple[str, str]] = set()
    for side in sides:
        key = (side.evidence_id, side.value)
        if key in seen:
            continue
        seen.add(key)
        out.append(side)
    return out


def _topic(
    span: ResolvedSource,
    query_tokens: set[str],
    settings: GroundingSettings,
) -> str:
    """Query terms naming the measure this source reports.

    The opening of a span is where a figure says what it is
    ("Equilibrium adsorption capacity was 46.2 mg/g"), so that window, not the whole
    paragraph, decides whether two figures talk about the same thing.
    """

    window = span.text[: settings.topic_window * 3]
    shared = sorted(content_tokens(window) & query_tokens, key=len, reverse=True)
    return "|".join(shared[:2])


def _metric_label(topic: str, unit: str | None) -> str:
    parts = [token for token in topic.split("|") if token]
    label = " ".join(parts) if parts else "同一指标"
    return f"{label}（{unit}）" if unit else label
