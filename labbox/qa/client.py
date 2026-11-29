"""The answer-client seam: how a model is plugged in, and what QA demands back.

Nothing here talks to a network. Whoever owns model access (the Agent layer)
implements `answer(request) -> AnswerDraft`; the service stays free of provider
details and validates every claim against the retrieved material before anything is
saved. The draft is deliberately *not* a finished answer string: an answer has to be
reducible to typed claims with evidence ids, or the gate cannot tell a quoted fact
from a remembered one.

    ClaimDraft.kind          -> paper_fact | synthesis | suggestion | box_record
    ClaimDraft.evidence_ids  -> ids this request handed out, nothing else
    ClaimDraft.quotes        -> optional, one per evidence id, source wording verbatim

`AnswerRequest.instruction` spells the rules out to the model, including the ones
the gate will enforce: no memory facts, no reconciling disagreeing papers, and an
explicit statement of whatever the material cannot answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from labbox.parsing.models import ErrorInfo

from .errors import (
    ANSWER_CLIENT_EMPTY,
    ANSWER_CLIENT_FAILED,
    ANSWER_CLIENT_UNAVAILABLE,
    AnswerError,
    as_error_info,
)
from .models import CLAIM_KIND_LABELS, CLAIM_KINDS, KIND_PAPER_FACT, SOURCE_NOTE, SOURCE_PAPER_SPAN
from .sources import RetrievedSource

INSUFFICIENT_EVIDENCE_LINE = "在当前课题盒子的资料中未找到足够依据。"


def _kind_label(source: RetrievedSource) -> str:
    """How the material is described to the model, named by what it actually is.

    A card field is shown as the paper span behind it, with the field noted, so the
    model quotes the span's words instead of the card's summarised value.
    """

    if source.card is not None:
        return f"论文片段（来自实验卡片「{source.card.locator()}」的依据）"
    if source.source_type == SOURCE_PAPER_SPAN:
        return "论文片段"
    if source.source_type == SOURCE_NOTE:
        return "盒内笔记（用户自己的记录，不是论文结论）"
    return "盒内资料"

_RULES = (
    "1. 只使用下面按 [编号] 列出的资料。不得把模型记忆、领域常识或资料之外的论文内容写成论文事实。",
    "2. 每条关键事实、数字、比较结果都要紧跟它所依据的资料编号；主题相似不构成依据。",
    "3. 引用文字必须逐字来自资料原文，不要改写成看起来像原文的句子。",
    "4. 跨多条资料的归纳标记为 synthesis，并引用全部支持该归纳的来源。",
    "5. 针对用户的后续做法标记为 suggestion，不得写成论文结论；若该建议基于盒内资料，引用对应编号。",
    "6. 笔记等盒内自有资料只能写成 box_record，不得写成论文事实；论文事实必须引用论文片段。",
    "7. 资料之间报告不一致时，分别陈述各自的数值和来源，不要合并、取舍或指定正确答案。",
    f"8. 资料不足以回答的部分，放入 unanswered 并明确说明；不要猜测或用弱相关资料填补：{INSUFFICIENT_EVIDENCE_LINE}",
)


@dataclass
class AnswerRequest:
    """One grounded question: the box, the wording, and the retrieved material."""

    box_id: str
    question: str
    answer_type: str
    sources: list[RetrievedSource] = field(default_factory=list)
    request_id: str | None = None
    feedback: str | None = None

    @property
    def source_labels(self) -> dict[str, str]:
        return {source.source_id: f"[{index}]" for index, source in enumerate(self.sources, start=1)}

    def material_block(self) -> str:
        """The numbered material list the model is allowed to use."""

        if not self.sources:
            return "（本次检索没有可用资料）"
        out: list[str] = []
        for index, source in enumerate(self.sources, start=1):
            label = source.label or source.source_id
            position = source.locator or "位置未知"
            out.append(f"[{index}] {_kind_label(source)}｜{label}｜{position}\n原文：{source.text}")
        return "\n\n".join(out)

    def instruction(self) -> str:
        rules = "\n".join(_RULES)
        kinds = "、".join(f"{index}={CLAIM_KIND_LABELS[index]}" for index in CLAIM_KINDS)
        header = (
            f"课题盒子内问答。请只依据下列资料回答，并把回答拆成若干条说法（claim），"
            f"kind 取值：{kinds}。\n"
        )
        if self.feedback:
            header += f"\n上一稿的问题：\n{self.feedback}\n"
        return header + rules

    def to_dict(self) -> dict[str, object]:
        return {
            "box_id": self.box_id,
            "question": self.question,
            "answer_type": self.answer_type,
            "sources": [source.source_id for source in self.sources],
        }


@dataclass
class ClaimDraft:
    """One proposed sentence, as the model framed it."""

    kind: str
    text: str
    evidence_ids: list[str] = field(default_factory=list)
    quotes: list[str | None] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> "ClaimDraft":
        evidence = raw.get("evidence_ids") or raw.get("evidence_id") or []
        if isinstance(evidence, str):
            evidence = [evidence]
        quotes = raw.get("quotes") or []
        if isinstance(quotes, str):
            quotes = [quotes]
        return cls(
            kind=str(raw.get("kind") or KIND_PAPER_FACT),
            text=str(raw.get("text") or ""),
            evidence_ids=[str(item) for item in evidence],
            quotes=[None if item is None else str(item) for item in quotes],
        )


@dataclass
class AnswerDraft:
    """Everything a client returns for one question."""

    claims: list[ClaimDraft] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)
    notes: str | None = None

    @classmethod
    def from_payload(cls, payload: object) -> "AnswerDraft":
        """Accept an object, a dict, or a JSON-ish mapping from a provider."""

        if isinstance(payload, AnswerDraft):
            return payload
        if isinstance(payload, str):
            import json

            try:
                payload = json.loads(payload)
            except ValueError:
                raise AnswerError(
                    ANSWER_CLIENT_FAILED, details={"reason": "not_json"}
                ) from None
        if payload is None:
            raise AnswerError(ANSWER_CLIENT_EMPTY)
        if not isinstance(payload, dict):
            raise AnswerError(
                ANSWER_CLIENT_FAILED, details={"reason": type(payload).__name__}
            )
        claims = payload.get("claims") or payload.get("sentences") or []
        if not isinstance(claims, list):
            raise AnswerError(ANSWER_CLIENT_FAILED, details={"reason": "claims_not_list"})
        unanswered = payload.get("unanswered") or []
        if isinstance(unanswered, str):
            unanswered = [unanswered]
        return cls(
            claims=[
                ClaimDraft.from_dict(item) if isinstance(item, dict) else item
                for item in claims
                if isinstance(item, (dict, ClaimDraft))
            ],
            unanswered=[str(item) for item in unanswered],
            notes=payload.get("notes"),
        )


class AnswerClient(Protocol):
    """Contract for the model behind a grounded answer.

    Raise `AnswerError` for an upstream failure; any other exception is reported as
    `ANSWER_CLIENT_UNAVAILABLE` so provider text never reaches the UI.
    """

    def answer(self, request: AnswerRequest) -> AnswerDraft | dict[str, object]:
        ...


def call_answer(client: object, request: AnswerRequest) -> AnswerDraft:
    """Run one request through `client` and normalise what came back.

    Raises `AnswerError`: the service decides whether that is a `failed` record, so
    an unreachable model is never reported as an answer with no citations.
    """

    try:
        payload = client.answer(request)  # type: ignore[attr-defined]
    except AnswerError:
        raise
    except Exception as exc:  # noqa: BLE001 - provider failures are data, not crashes
        error = as_error_info(exc)
        raise AnswerError(
            error.code if error.code == ANSWER_CLIENT_UNAVAILABLE else ANSWER_CLIENT_FAILED,
            message=error.message,
            details=error.details,
        ) from None
    draft = AnswerDraft.from_payload(payload)
    if not draft.claims and not draft.unanswered:
        raise AnswerError(ANSWER_CLIENT_EMPTY)
    return draft
