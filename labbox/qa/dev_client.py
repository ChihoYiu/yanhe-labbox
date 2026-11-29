"""Dev-only answer client, so the UI can be built before a model is available.

There is no model service in this repository and no credentials in this
environment, so real generated answers are unverified. This stand-in exists so
member A can build citation chips, 论文事实／综合归纳／建议 styling and the retry
states against a shaped result — and it is deliberately incapable of inventing a
fact: every sentence it returns is a literal slice of a retrieved source, quoted
back verbatim, with the source id attached.

Anything it produces is stamped `client_kind="dev_extractive"` and carries a
warning saying the text is an extract, not a model answer. Production must inject
a real `AnswerClient`.
"""

from __future__ import annotations

from .client import AnswerDraft, AnswerRequest, ClaimDraft
from .models import KIND_BOX_RECORD, KIND_PAPER_FACT, KIND_SYNTHESIS
from .verify import content_tokens, split_sentences

DEV_WARNING = (
    "本次回答由本地抽取式占位客户端生成：内容均为检索到的原文句子，"
    "未经模型归纳，接入真实模型后请重新生成。"
)


class DevExtractiveClient:
    """Deterministic, obviously-limited stand-in for a grounded answer model."""

    is_placeholder = True
    client_name = "dev_extractive"
    warning = DEV_WARNING

    def __init__(self, *, max_claims: int = 4, max_source_chars: int = 260) -> None:
        self.max_claims = max_claims
        self.max_source_chars = max_source_chars
        self.calls: list[AnswerRequest] = []

    def answer(self, request: AnswerRequest) -> AnswerDraft:
        self.calls.append(request)
        if not request.sources:
            return AnswerDraft(claims=[], unanswered=["当前课题盒子中没有可用资料。"])

        query_tokens = content_tokens(request.question)
        ranked = sorted(
            (
                (
                    self._overlap(sentence, query_tokens),
                    -index,
                    source,
                    sentence,
                )
                for index, source in enumerate(request.sources)
                for sentence in split_sentences(source.text)
            ),
            key=lambda item: (-item[0], -item[1]),
        )

        claims: list[ClaimDraft] = []
        used: set[tuple[str, str]] = set()
        for score, _negative, source, sentence in ranked:
            if score <= 0:
                continue
            if len(claims) >= self.max_claims:
                break
            key = (source.source_id, sentence)
            if key in used:
                continue
            used.add(key)
            text = sentence if len(sentence) <= self.max_source_chars else sentence[: self.max_source_chars].rstrip()
            claims.append(
                ClaimDraft(
                    # A note quoted back is the user's own record, not a paper fact.
                    kind=KIND_PAPER_FACT if source.paper_id else KIND_BOX_RECORD,
                    text=text,
                    evidence_ids=[source.source_id],
                    quotes=[text],
                )
            )

        claims.extend(self._syntheses(claims, request))
        unanswered = [] if claims else ["在当前课题盒子的资料中未找到可摘录的相关句子。"]
        return AnswerDraft(claims=claims, unanswered=unanswered, notes=self.client_name)

    def _syntheses(self, claims: list[ClaimDraft], request: AnswerRequest) -> list[ClaimDraft]:
        """One 综合归纳 per pair of papers that really do both answer the question.

        The sentence is the two quoted facts side by side, so the claim cannot say
        more than its two citations: an归纳 that outruns its sources is exactly what
        this client is not allowed to produce.
        """

        by_paper: dict[str, list[ClaimDraft]] = {}
        label_of = {source.source_id: source.paper_id or source.source_id for source in request.sources}
        for claim in claims:
            by_paper.setdefault(label_of.get(claim.evidence_ids[0], ""), []).append(claim)
        groups = [items for items in by_paper.values() if items]
        if len(groups) < 2:
            return []
        out: list[ClaimDraft] = []
        for first, second in zip(groups, groups[1:]):
            if len(out) >= 2:
                break
            left, right = first[0], second[0]
            evidence_ids = list(dict.fromkeys(left.evidence_ids + right.evidence_ids))
            quotes = list(left.quotes) + list(right.quotes)
            out.append(
                ClaimDraft(
                    kind=KIND_SYNTHESIS,
                    text=f"{left.text} 同时，{right.text}",
                    evidence_ids=evidence_ids,
                    quotes=quotes,
                )
            )
        return out

    @staticmethod
    def _overlap(sentence: str, query_tokens: set[str]) -> int:
        return len(content_tokens(sentence) & query_tokens)
