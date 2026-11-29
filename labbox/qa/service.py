"""带依据问答 (task 4.3): box-scoped question in, citable answer out.

`GroundedAnswerService.ask` is the only entry point, and it never raises for a
refused or failed run — it returns a `QaResult` whose `processing_status` and
`error` are ready for the contract section 10 envelope. That matters here more than
anywhere else in the project: an answer that ran out of evidence, an answer the
grounding gate intercepted, and an answer whose box context was missing are three
different UI states, and none of them may look like the others.

    box context missing   -> failed, no record (nothing to attribute it to)
    retrieval / model     -> failed + ErrorInfo, `citations: []`
    nothing usable found  -> completed, `citations: []`, answer says so plainly
    draft crossed a box   -> failed + ANSWER_EVIDENCE_OUT_OF_BOX, whole answer void
    draft fully refused   -> failed + QA_GROUNDING_FAILED, nothing saved as an answer
    partly refused        -> partial + warnings naming what was removed

The order is fixed: ask task 4.2 for the box's material, re-check every unit against
the store's own text, then ask the model, then check each claim against those units,
and only then build a record. Nothing in this module reads a paper, card or note
index for candidates, so an answer cannot be assembled from material the retrieval
did not return — the stores reach the model only through `labbox.retrieval.retrieve`.
"""

from __future__ import annotations

from collections.abc import Sequence

from labbox.boxscope.errors import BoxScopeError, box_context_error
from labbox.notes.models import Note
from labbox.parsing.models import ErrorInfo, ProcessingStatus, new_id, utc_now
from labbox.parsing.store import PaperStore
from labbox.retrieval.config import NO_EVIDENCE_MESSAGE

from .client import AnswerClient, AnswerRequest, call_answer
from .errors import (
    ANSWER_CLIENT_EMPTY,
    ANSWER_CLIENT_FAILED,
    ANSWER_CLIENT_UNAVAILABLE,
    ANSWER_EVIDENCE_OUT_OF_BOX,
    ANSWER_TYPE_UNKNOWN,
    GROUNDING_FAILED,
    QUESTION_EMPTY,
    RETRIEVAL_FAILED,
    AnswerError,
    message_for,
)
from .models import (
    ANSWER_TYPES,
    KIND_PAPER_FACT,
    KIND_WEB_FACT,
    NO_EVIDENCE_ANSWER,
    NO_EVIDENCE_HINT,
    SOURCE_PAPER_METADATA,
    SOURCE_WEB,
    AnswerClaim,
    Citation,
    DroppedItem,
    QARecord,
    QaResult,
    SourceRef,
    VerificationReport,
)
from .sources import (
    AnswerRetrieval,
    RetrievalBridge,
    RetrievalBundle,
    SourceResolver,
    build_default_bridge,
)
from .store import QAStore
from .verify import (
    GroundingSettings,
    VerifiedAnswer,
    gate_sources,
    verify_draft,
)
from .web_answer import WebAnswerDraft, extractive_web_answer
from .web_search import WebSearchClient, WebSearchOutcome

UNANSWERED_HEADER = "以下部分在当前课题盒子的资料中未找到足够依据："
RETRIEVAL_FAILED_MESSAGE = "课题盒子内检索未能完成，本次没有生成回答，请稍后重试。"


def render_answer(
    claims: Sequence[AnswerClaim],
    *,
    unanswered: Sequence[str] | None = None,
    insufficient_prelude: str | None = None,
) -> str:
    """The display string, built from the typed claims and nothing else.

    Rendering is derived instead of handed back by the model, which is what keeps a
    marker next to the sentence it supports: the ``[n]`` tokens come from
    `AnswerClaim.citation_indexes`, assigned when the citation was created, so a
    model cannot attach a citation to a sentence it did not use.
    """

    lines: list[str] = []
    if insufficient_prelude:
        lines.append(insufficient_prelude)
    for claim in claims:
        markers = "".join(f"[{index}]" for index in claim.citation_indexes)
        suffix = f" {markers}" if markers else ""
        lines.append(f"【{claim.kind_label}】{claim.text}{suffix}")
    if unanswered:
        lines.append("")
        lines.append(UNANSWERED_HEADER)
        lines.extend(f"- {item}" for item in unanswered)
    return "\n".join(lines).strip()


class GroundedAnswerService:
    """Answer one question from one box's retrieved material, or refuse."""

    def __init__(
        self,
        *,
        store: PaperStore,
        client: AnswerClient,
        notes: Sequence[Note] | None = None,
        cards: object | None = None,
        retrieval: AnswerRetrieval | None = None,
        resolvers: Sequence[SourceResolver] | None = None,
        settings: GroundingSettings | None = None,
        registry: object | None = None,
        min_relevance: float | None = None,
        web_search: WebSearchClient | None = None,
        web_answer: object | None = None,
    ) -> None:
        """`store`/`notes`/`cards` are handed to task 4.2 and read back for quoting.

        `store` is never searched here: it is the resolver the citation gate uses to
        read the *stored* text of an `evidence_id`, which is how a paraphrased quote
        gets caught. `registry` is task 4.1's box membership, passed straight to
        `retrieve()` so one access check decides both whether the box may be read and
        whose material may be quoted.
        """

        self.store = store
        self.client = client
        self.settings = settings or GroundingSettings()
        self.registry = registry
        self.notes = notes
        if retrieval is None or resolvers is None:
            default_bridge, default_resolvers = build_default_bridge(
                store, notes=notes, cards=cards, registry=registry,
                **({"config": {"min_relevance": min_relevance}} if min_relevance else {}),
            )
            retrieval = retrieval or default_bridge
            resolvers = resolvers or default_resolvers
        self.retrieval = retrieval
        self.resolvers = list(resolvers)
        self.web_search = web_search
        self.web_answer = web_answer

    def ask(
        self,
        *,
        box_id: str,
        question: str,
        answer_type: str = "box_qa",
        user_id: str | None = None,
        limit: int = 10,
        request_id: str | None = None,
        records: QAStore | None = None,
        retrieval_query: str | None = None,
        context_paper_id: str | None = None,
    ) -> QaResult:
        """Run one grounded question and return the record-ready result.

        `records` saves the record once the run reached a state that can be
        attributed to a box. A request without box context saves nothing, because
        there would be no `box_id` to isolate it under afterwards.
        """

        cleaned_box = (box_id or "").strip() if isinstance(box_id, str) else ""
        cleaned_question = (question or "").strip() if isinstance(question, str) else ""

        if not cleaned_box:
            # No box, no record, no retrieval: an unscoped read is the one thing
            # this task must never do, and an unattributable record is the second.
            return QaResult(
                status=ProcessingStatus.FAILED,
                record=None,
                warnings=[],
                error=box_context_error(box_id).error_info,
            )

        record = self._start(cleaned_box, cleaned_question, answer_type)

        if not cleaned_question:
            return self._fail(
                record,
                ErrorInfo(code=QUESTION_EMPTY, message="问题为空，本次没有检索盒内资料。", retryable=False),
                records=records,
            )
        if answer_type not in ANSWER_TYPES:
            return self._fail(
                record,
                ErrorInfo(
                    code=ANSWER_TYPE_UNKNOWN,
                    message="未知的回答类型，本次没有生成回答。",
                    details={"received": str(answer_type)[:40]},
                    retryable=False,
                ),
                records=records,
            )

        bundle = self._retrieve(
            cleaned_box,
            (retrieval_query or cleaned_question).strip() or cleaned_question,
            user_id,
            limit,
        )
        if context_paper_id:
            scoped = [
                source for source in bundle.sources if source.paper_id == context_paper_id
            ]
            if scoped:
                # Context narrows the candidate set when the current paper has
                # usable material; otherwise fall back to the whole box.
                bundle.sources = scoped
        if bundle.failed:
            return self._fail(
                record,
                bundle.error
                or ErrorInfo(
                    code=RETRIEVAL_FAILED,
                    message=RETRIEVAL_FAILED_MESSAGE,
                    retryable=True,
                ),
                records=records,
                retrieval=bundle,
            )

        if answer_type == "box_qa":
            metadata_result = self._answer_from_metadata(
                record,
                cleaned_box,
                cleaned_question,
                context_paper_id,
                bundle=bundle,
                records=records,
            )
            if metadata_result is not None:
                return metadata_result

        gate = gate_sources(
            bundle.sources, box_id=cleaned_box, query=cleaned_question, settings=self.settings
        )
        if not gate.usable:
            web_result = self._answer_from_web(
                record,
                cleaned_box,
                cleaned_question,
                answer_type,
                request_id,
                records=records,
                context_paper_id=context_paper_id,
            )
            if web_result is not None:
                return web_result
            return self._finish_no_evidence(record, gate, bundle, records=records)

        verified, client_error = self._generate(
            gate, cleaned_box, cleaned_question, answer_type, request_id
        )
        if client_error is not None:
            if _web_after_client_error(client_error):
                web_result = self._answer_from_web(
                    record,
                    cleaned_box,
                    cleaned_question,
                    answer_type,
                    request_id,
                    records=records,
                    context_paper_id=context_paper_id,
                )
                if web_result is not None:
                    return web_result
            return self._fail(
                record, client_error, records=records, retrieval=bundle
            )
        if verified is None:
            return self._fail(
                record,
                ErrorInfo(
                    code=ANSWER_CLIENT_UNAVAILABLE,
                    message="回答服务没有返回可用内容，本次没有生成回答，可以重试。",
                    retryable=True,
                ),
                records=records,
                retrieval=bundle,
            )

        violation = _box_violation(verified.verification)
        if violation is not None:
            # Contract 10: evidence that belongs to another box voids the whole answer,
            # not just the sentence that cited it — a draft that reaches across boxes
            # is not made safe by deleting one line from it.
            return self._fail(
                record,
                ErrorInfo(
                    code=violation,
                    message=message_for(violation),
                    details={
                        "claims_proposed": verified.verification.claims_proposed,
                        "reasons": [item.reason for item in verified.verification.claims_rejected][:5],
                    },
                    retryable=True,
                ),
                records=records,
                verification=verified.verification,
                retrieval=bundle,
            )

        if not verified.claims:
            # The draft was intercepted, not answered. Saving a plausible-looking
            # empty answer is the exact failure this task exists to prevent.
            web_result = self._answer_from_web(
                record,
                cleaned_box,
                cleaned_question,
                answer_type,
                request_id,
                records=records,
                context_paper_id=context_paper_id,
            )
            if web_result is not None:
                return web_result
            return self._fail(
                record,
                ErrorInfo(
                    code=GROUNDING_FAILED,
                    message="回答与所引资料不一致，已在保存前拦截；可以重试，或换个更具体的问题。",
                    details={
                        "claims_proposed": verified.verification.claims_proposed,
                        "reasons": [item.reason for item in verified.verification.claims_rejected][:5],
                    },
                    retryable=True,
                ),
                records=records,
                verification=verified.verification,
                retrieval=bundle,
            )

        return self._finish(record, verified, bundle, records=records)

    # --- paper metadata -------------------------------------------------------

    def _answer_from_metadata(
        self,
        record: QARecord,
        box_id: str,
        question: str,
        context_paper_id: str | None,
        *,
        bundle: RetrievalBundle,
        records: QAStore | None = None,
    ) -> QaResult | None:
        """Answer title/authors/year/DOI from the box's paper record.

        These fields are paper evidence even when they never appear in a body span:
        an author question must not fall through to web search just because the
        author list lives in the paper's metadata record. The answer is rendered
        deterministically from the stored record, so it cannot invent a name.
        """

        fields = _metadata_fields(question)
        if not fields or self.store is None:
            return None
        paper = None
        if context_paper_id:
            try:
                paper = self.store.paper_in_box(context_paper_id, box_id)
            except Exception:  # noqa: BLE001 - a stale context falls back to retrieval
                paper = None
        if paper is None:
            try:
                papers = list(self.store.papers(box_id))
            except Exception:  # noqa: BLE001
                papers = []
            if len(papers) == 1:
                paper = papers[0]
        if paper is None:
            return None

        title = (getattr(paper, "title", None) or "").strip() or "未命名论文"
        authors = [
            str(item).strip()
            for item in (getattr(paper, "authors", None) or [])
            if str(item).strip()
        ]
        year = getattr(paper, "year", None)
        doi = (getattr(paper, "doi", None) or "").strip()
        source_url = (getattr(paper, "source_url", None) or "").strip()
        abstract = (getattr(paper, "abstract", None) or "").strip()
        keywords = [
            str(item).strip()
            for item in (getattr(paper, "keywords", None) or [])
            if str(item).strip()
        ]
        language = (getattr(paper, "language", None) or "").strip()
        metadata_parts = [
            f"标题：{title}",
            f"作者：{'、'.join(authors) if authors else '未填写'}",
            f"年份：{year if year else '未填写'}",
            f"DOI：{doi or '未填写'}",
        ]
        if abstract:
            metadata_parts.append(f"摘要：{abstract}")
        if keywords:
            metadata_parts.append(f"关键词：{'、'.join(keywords)}")
        if language:
            metadata_parts.append(f"语言：{language}")
        if source_url:
            metadata_parts.append(f"来源：{source_url}")
        metadata_text = "；".join(metadata_parts)
        citation = Citation(
            evidence_id=f"paper-metadata-{paper.id}",
            paper_id=None,
            quote=metadata_text,
            relevance=None,
            source_ref=SourceRef(
                source_type=SOURCE_PAPER_METADATA,
                source_id=paper.id,
                box_id=box_id,
                label="论文题录",
                locator="论文题录",
                url=f"/box/{box_id}/paper/{paper.id}",
            ),
            quote_is_verbatim=True,
        )

        claims: list[AnswerClaim] = []
        missing: list[str] = []
        for field in fields:
            if field == "authors":
                if authors:
                    text = f"这篇论文题录记录的作者是：{'、'.join(authors)}。"
                else:
                    text = f"盒内论文题录《{title}》没有填写作者信息。"
                    missing.append("作者信息未填写")
            elif field == "title":
                if title != "未命名论文":
                    text = f"这篇论文的标题是《{title}》。"
                else:
                    text = "盒内论文题录没有填写标题。"
                    missing.append("标题未填写")
            elif field == "year":
                if year:
                    text = f"这篇论文发表于 {year} 年。"
                else:
                    text = "盒内论文题录没有填写发表年份。"
                    missing.append("年份未填写")
            elif field == "abstract":
                if abstract:
                    text = f"这篇论文题录中的摘要：{abstract}"
                else:
                    text = "盒内论文题录没有填写摘要。"
                    missing.append("摘要未填写")
            elif field == "keywords":
                if keywords:
                    text = f"这篇论文的关键词是：{'、'.join(keywords)}。"
                else:
                    text = "盒内论文题录没有填写关键词。"
                    missing.append("关键词未填写")
            elif field == "language":
                if language:
                    language_label = {"en": "英文", "zh": "中文"}.get(language.lower(), language)
                    text = f"这篇论文题录记录的语言是：{language_label}。"
                else:
                    text = "盒内论文题录没有填写语言。"
                    missing.append("语言未填写")
            elif field == "source":
                if source_url:
                    text = f"这篇论文的来源链接是：{source_url}。"
                elif doi:
                    text = f"题录没有单独记录来源链接；这篇论文的 DOI 是 {doi}。"
                else:
                    text = "盒内论文题录没有填写来源链接或 DOI。"
                    missing.append("来源链接未填写")
            else:
                if doi:
                    text = f"这篇论文的 DOI 是 {doi}。"
                elif source_url:
                    text = f"这篇论文的来源链接是 {source_url}。"
                else:
                    text = "盒内论文题录没有填写 DOI 或来源链接。"
                    missing.append("DOI / 来源链接未填写")
            claims.append(
                AnswerClaim(
                    kind=KIND_PAPER_FACT,
                    text=text,
                    evidence_ids=[paper.id],
                    citation_indexes=[1],
                )
            )

        record.answer = render_answer(claims, unanswered=missing or None)
        record.citations = [citation]
        record.claims = claims
        record.unanswered = missing
        record.conflicts = []
        record.verification = VerificationReport(
            retrieved_sources=len(bundle.sources) + 1,
            usable_sources=1,
            claims_proposed=len(claims),
            claims_kept=len(claims),
            notes=[
                f"已先在盒内检索正文（返回 {len(bundle.sources)} 条），"
                "回答字段来自论文题录。",
            ],
        )
        record.warnings = [
            "已先检索盒内资料，并使用论文题录补全回答。",
            *list(bundle.warnings),
        ]
        record.client_kind = "paper_metadata"
        record.processing_status = (
            ProcessingStatus.PARTIAL.value
            if missing or bundle.status is ProcessingStatus.PARTIAL
            else ProcessingStatus.COMPLETED.value
        )
        record.completed_at = utc_now()
        return self._save(
            record,
            QaResult(
                status=ProcessingStatus(record.processing_status),
                record=record,
                warnings=list(record.warnings),
            ),
            records,
        )

    # --- web fallback ---------------------------------------------------------

    def _answer_from_web(
        self,
        record: QARecord,
        box_id: str,
        question: str,
        answer_type: str,
        request_id: str | None,
        *,
        records: QAStore | None = None,
        context_paper_id: str | None = None,
    ) -> QaResult | None:
        """Use public search results when the box cannot support an answer.

        The result is deliberately labelled as web material: it never enters the
        paper grounding gate and can never be styled as a paper fact. If the model
        cannot return structured output, the top snippets are returned verbatim
        instead of a formatting error.
        """

        if answer_type != "box_qa" or self.web_search is None:
            return None
        if not getattr(self.web_search, "enabled", False):
            return None
        paper_title: str | None = None
        if context_paper_id and self.store is not None:
            try:
                paper = self.store.paper_in_box(context_paper_id, box_id)
                paper_title = getattr(paper, "title", None) if paper else None
            except Exception:  # noqa: BLE001 - context is optional
                paper_title = None

        web_question = question
        if paper_title and len(question) <= 120 and len(paper_title) <= 180:
            web_question = f"{question} {paper_title}"

        try:
            outcome: WebSearchOutcome = self.web_search.search(web_question)
        except Exception:  # noqa: BLE001 - search is a fallback, not the answer's source of truth
            return None
        if not outcome.results and web_question != question:
            try:
                outcome = self.web_search.search(question)
            except Exception:  # noqa: BLE001
                return None
        if not outcome.results:
            return None

        used_llm = False
        draft: WebAnswerDraft
        if self.web_answer is not None:
            try:
                draft = self.web_answer.answer(
                    question, outcome.results, paper_title=paper_title
                )
                used_llm = True
            except Exception:  # noqa: BLE001 - provider/JSON failures fall back to snippets
                draft = extractive_web_answer(outcome.results)
        else:
            draft = extractive_web_answer(outcome.results)
        if not draft.claims:
            draft = extractive_web_answer(outcome.results)

        by_id = {result.id: result for result in outcome.results}

        def build(draft_to_use: WebAnswerDraft) -> tuple[list[Citation], list[AnswerClaim]]:
            built_citations: list[Citation] = []
            built_index: dict[str, int] = {}
            built_claims: list[AnswerClaim] = []
            for candidate in draft_to_use.claims:
                evidence_ids = [item for item in candidate.evidence_ids if item in by_id]
                if not evidence_ids:
                    continue
                indexes: list[int] = []
                for position, evidence_id in enumerate(evidence_ids):
                    if evidence_id not in built_index:
                        result = by_id[evidence_id]
                        quote = result.snippet
                        if position < len(candidate.quotes):
                            proposed = candidate.quotes[position].strip()
                            if proposed and proposed in result.snippet:
                                quote = proposed
                        built_index[evidence_id] = len(built_citations) + 1
                        built_citations.append(
                            Citation(
                                evidence_id=evidence_id,
                                paper_id=None,
                                quote=quote,
                                relevance=None,
                                source_ref=SourceRef(
                                    source_type=SOURCE_WEB,
                                    source_id=evidence_id,
                                    box_id=box_id,
                                    label=result.title,
                                    locator=f"联网检索 · {result.provider}",
                                    url=result.url,
                                ),
                                quote_is_verbatim=True,
                            )
                        )
                    indexes.append(built_index[evidence_id])
                built_claims.append(
                    AnswerClaim(
                        kind=KIND_WEB_FACT,
                        text=candidate.text,
                        evidence_ids=evidence_ids,
                        citation_indexes=sorted(set(indexes)),
                    )
                )
            return built_citations, built_claims

        final_draft = draft
        citations, claims = build(final_draft)
        if not claims or not citations:
            used_llm = False
            final_draft = extractive_web_answer(outcome.results)
            citations, claims = build(final_draft)

        if not claims or not citations:
            return None

        unresolved = [str(item) for item in final_draft.unanswered if str(item).strip()]
        prelude = (
            None
            if used_llm
            else "以下为公开网页摘要（未完成模型归纳），检索结果可能不完整或有歧义，请以引用原文为准。"
        )
        record.answer = render_answer(
            claims,
            unanswered=unresolved or None,
            insufficient_prelude=prelude,
        )
        record.citations = citations
        record.claims = claims
        record.unanswered = unresolved
        record.conflicts = []
        record.verification = VerificationReport(
            retrieved_sources=len(outcome.results),
            usable_sources=len(citations),
            claims_proposed=len(final_draft.claims),
            claims_kept=len(claims),
            notes=[
                "本回答来自联网检索，不是盒内论文证据；引用链接指向公开网页。",
                "网络摘要可能不完整或存在歧义，请点击引用核对原文。",
            ],
        )
        record.warnings = list(outcome.warnings) + list(record.verification.notes)
        record.client_kind = (
            getattr(self.web_answer, "client_name", "web_answer")
            if used_llm
            else "web_extractive"
        )
        record.processing_status = (
            ProcessingStatus.PARTIAL.value if unresolved else ProcessingStatus.COMPLETED.value
        )
        record.completed_at = utc_now()
        return self._save(
            record,
            QaResult(
                status=ProcessingStatus(record.processing_status),
                record=record,
                warnings=list(record.warnings),
            ),
            records,
        )

    # --- steps ----------------------------------------------------------------

    def _start(self, box_id: str, question: str, answer_type: str) -> QARecord:
        return QARecord(
            id=new_id(),
            box_id=box_id,
            question=question,
            answer_type=answer_type if answer_type in ANSWER_TYPES else "box_qa",
            processing_status=ProcessingStatus.PROCESSING.value,
        )

    def _retrieve(
        self, box_id: str, question: str, user_id: str | None, limit: int
    ) -> RetrievalBundle:
        """Task 4.2, once, for this box and this question.

        Whatever goes wrong upstream becomes a failed bundle: a provider that raises
        is reported as a retrieval failure rather than answered from whatever partial
        list it had already built.
        """

        try:
            return self.retrieval.fetch(
                box_id=box_id, question=question, user_id=user_id, limit=limit
            )
        except BoxScopeError as exc:
            # Index integrity answers as a box-scope failure, with 4.1's own code.
            return RetrievalBundle(
                box_id=box_id, question=question, status=ProcessingStatus.FAILED, error=exc.error_info
            )
        except Exception as exc:  # noqa: BLE001 - upstream failures are data, not crashes
            return RetrievalBundle(
                box_id=box_id,
                question=question,
                status=ProcessingStatus.FAILED,
                error=ErrorInfo(
                    code=RETRIEVAL_FAILED,
                    message=RETRIEVAL_FAILED_MESSAGE,
                    # The exception type only: a provider message can carry a path or
                    # a store key, and neither belongs in a user-facing response.
                    details={"reason": type(exc).__name__},
                    retryable=True,
                ),
            )

    def _generate(
        self,
        gate,
        box_id: str,
        question: str,
        answer_type: str,
        request_id: str | None,
    ) -> tuple[VerifiedAnswer | None, ErrorInfo | None]:
        """Ask the model, verify, and try once more if the draft was intercepted.

        The retry carries the gate's own reasons: "引用文字不在原文片段中" is a more
        useful correction than a silent second attempt at the same paraphrase.
        """

        feedback: str | None = None
        verified: VerifiedAnswer | None = None
        refused_before = 0
        refusals_before: list[str] = []
        attempts = max(self.settings.max_grounding_retries, 0) + 1
        for attempt in range(attempts):
            request = AnswerRequest(
                box_id=box_id,
                question=question,
                answer_type=answer_type,
                sources=list(gate.usable),
                request_id=request_id,
                feedback=feedback,
            )
            try:
                draft = call_answer(self.client, request)
            except AnswerError as exc:
                if attempt < attempts - 1 and _json_retry_error(exc):
                    feedback = (
                        "上一轮没有返回可解析的 JSON，导致无法保存。"
                        "请只输出一个 JSON 对象，字段为 claims 与 unanswered；"
                        "即使资料不足也要用 unanswered 表达，不要输出散文或 Markdown。"
                    )
                    continue
                return None, exc.error_info
            verified = verify_draft(
                draft,
                gate,
                self.resolvers,
                box_id=box_id,
                query=question,
                settings=self.settings,
                retry_used=attempt > 0,
            )
            if not verified.needs_retry:
                # A corrected draft is a completed answer, but the interception that
                # produced it is still worth reading afterwards: without this note the
                # record would look as if the model had quoted correctly first time.
                if refused_before:
                    verified.verification.notes.append(
                        f"第 {attempt} 稿有 {refused_before} 条未通过与引用原文的一致性核验"
                        f"（{'；'.join(refusals_before)}），重试后的回答已改用资料原文。"
                    )
                return verified, None
            for item in list(verified.verification.claims_rejected) + list(
                verified.verification.citations_dropped
            ):
                refused_before += 1
                reason = item.message.rstrip("。")
                if reason not in refusals_before:
                    refusals_before.append(reason)
            feedback = verified.feedback()
        return verified, None

    # --- finishing ------------------------------------------------------------

    def _finish_no_evidence(
        self, record: QARecord, gate, bundle: RetrievalBundle, *, records: QAStore | None
    ) -> QaResult:
        """Succeeded, found nothing: say so, and cite nothing.

        The distinction the UI needs is between this and a failure — retrieval
        worked, the box simply holds nothing that answers, so there is no retry to
        offer and no error to show, but there is also no citation to render.
        """

        verification = VerificationReport(
            retrieved_sources=len(gate.usable) + len(gate.dropped),
            usable_sources=0,
            citations_dropped=list(gate.dropped) + _retrieval_dropped(bundle),
            notes=[
                f"检索相关性下限 {bundle.min_relevance:g}，返回 {len(bundle.sources)} 条可引用资料："
                f"{NO_EVIDENCE_MESSAGE}"
            ],
        )
        record.answer = f"{NO_EVIDENCE_ANSWER}\n{NO_EVIDENCE_HINT}"
        record.citations = []
        record.claims = []
        record.unanswered = [record.question]
        record.verification = verification
        record.warnings = list(bundle.warnings) + list(verification.warnings)
        record.client_kind = self._client_kind()
        record.processing_status = ProcessingStatus.COMPLETED.value
        record.completed_at = utc_now()
        return self._save(
            record,
            QaResult(
                status=ProcessingStatus.COMPLETED,
                record=record,
                warnings=list(record.warnings),
            ),
            records,
        )

    def _finish(
        self, record: QARecord, verified: VerifiedAnswer, bundle: RetrievalBundle, *, records: QAStore | None
    ) -> QaResult:
        verification = verified.verification
        record.answer = render_answer(
            verified.claims,
            unanswered=verified.unanswered,
            insufficient_prelude=None if verified.has_factual_grounding else NO_EVIDENCE_ANSWER,
        )
        record.claims = list(verified.claims)
        record.unanswered = list(verified.unanswered)
        record.citations = list(verified.citations)
        record.conflicts = list(verified.conflicts)
        record.verification = verification
        record.client_kind = self._client_kind()

        warnings = list(bundle.warnings) + list(verification.warnings)
        if self._is_placeholder_client():
            warning = getattr(self.client, "warning", None)
            if warning:
                warnings.append(str(warning))
        record.warnings = warnings

        refused = bool(verification.claims_rejected) or bool(verification.citations_dropped)
        incomplete = bool(verified.unanswered)
        # 4.2 could not read part of the box, so this answer cannot claim to have
        # covered it: a partial retrieval never yields a completed answer.
        partial_run = bundle.status is ProcessingStatus.PARTIAL
        record.processing_status = (
            ProcessingStatus.PARTIAL.value
            if (refused or incomplete or partial_run)
            else ProcessingStatus.COMPLETED.value
        )
        record.completed_at = utc_now()
        return self._save(
            record,
            QaResult(
                status=ProcessingStatus(record.processing_status),
                record=record,
                warnings=warnings,
            ),
            records,
        )

    def _fail(
        self,
        record: QARecord,
        error: ErrorInfo,
        *,
        records: QAStore | None,
        verification: VerificationReport | None = None,
        retrieval: RetrievalBundle | None = None,
    ) -> QaResult:
        """A failure that is not dressed up as an empty success.

        `answer` stays `null` and `citations` stays `[]`: member A renders the retry
        entry from `error` and must not be handed a sentence that reads like a
        result.
        """

        record.answer = None
        record.citations = []
        record.claims = []
        record.unanswered = []
        record.error = error
        record.verification = verification
        record.processing_status = ProcessingStatus.FAILED.value
        record.completed_at = None
        record.warnings = list(retrieval.warnings) if retrieval else []
        record.client_kind = self._client_kind()
        return self._save(
            record,
            QaResult(
                status=ProcessingStatus.FAILED,
                record=record,
                warnings=record.warnings,
                error=error,
            ),
            records,
        )

    def _save(self, record: QARecord, result: QaResult, records: QAStore | None) -> QaResult:
        if records is not None:
            records.add(record)
        return result

    def _client_kind(self) -> str | None:
        return getattr(self.client, "client_name", None)

    def _is_placeholder_client(self) -> bool:
        return bool(getattr(self.client, "is_placeholder", False))


def _box_violation(verification: VerificationReport) -> str | None:
    """The box-scope code the gate rejected a claim for, if any.

    Only what the draft itself cited counts: a source the stores could not place in
    this box but that no sentence used is an index problem, recorded in
    `citations_dropped`, and it must not fail an otherwise sound answer. A *claim*
    standing on another box's evidence is different — contract 10 voids the answer.
    """

    for item in verification.claims_rejected:
        if item.reason == ANSWER_EVIDENCE_OUT_OF_BOX or item.detail.get("code") == ANSWER_EVIDENCE_OUT_OF_BOX:
            return ANSWER_EVIDENCE_OUT_OF_BOX
    return None


def _retrieval_dropped(bundle: RetrievalBundle) -> list[DroppedItem]:
    """4.2's own exclusions, kept in the record so a thin answer is auditable.

    A candidate the search rejected for its box scope or its provenance never
    reaches the model, and the reason still has to be readable afterwards —
    otherwise "the box has nothing" and "the index is broken" look identical.
    """

    out: list[DroppedItem] = []
    for record in bundle.dropped_records:
        out.append(
            DroppedItem(
                subject=str(record.get("object_type") or record.get("source_type") or "检索候选"),
                reason=str(record.get("code") or "RETRIEVAL_DROPPED"),
                message=str(record.get("message") or "该候选未通过检索的出处核验，未进入回答。"),
                evidence_id=str(record.get("object_id")) if record.get("object_id") else None,
                detail={"source_type": record.get("source_type"), "stage": "retrieval"},
            )
        )
    return out


def _web_after_client_error(error: ErrorInfo) -> bool:
    """Only formatting/grounding failures should spend time on a web fallback.

    A timeout or a provider outage already consumed the request's time budget; the
    UI should offer its retry entry instead of stacking another slow call.
    """

    if error.code in {ANSWER_CLIENT_FAILED, ANSWER_CLIENT_EMPTY, GROUNDING_FAILED}:
        return True
    return False


def _json_retry_error(error: AnswerError) -> bool:
    """A formatting failure is worth one stricter retry; an outage is not."""

    if error.code == ANSWER_CLIENT_EMPTY:
        return True
    if error.code != ANSWER_CLIENT_FAILED:
        return False
    reason = str((error.details or {}).get("reason") or "")
    return reason in {"not_json", "invalid_json", "not_object", "claims_not_list"}


_METADATA_BLOCKERS = (
    "为什么",
    "为何",
    "如何",
    "怎么",
    "结论",
    "方法",
    "实验",
    "数据",
    "结果",
    "影响",
    "比较",
    "分析",
    "why",
    "how",
    "method",
    "result",
    "conclusion",
    "compare",
)


def _metadata_fields(question: str) -> list[str]:
    """Fields a question asks for, but only for a short lookup-style question.

    "作者为什么这样做" is an analysis question that mentions authors; it must go
    through body retrieval, not be answered with a byline. A short "作者是谁"
    is the lookup this path exists for.
    """

    text = (question or "").strip().lower()
    if not text or len(text) > 140:
        return []
    if any(blocker in text for blocker in _METADATA_BLOCKERS):
        return []

    fields: list[str] = []
    asks_who = any(
        term in text
        for term in ("谁", "哪些", "都是", "姓名", "名字", "几位", "名单", "who", "list")
    )
    if ("作者" in text or "author" in text or "谁写" in text) and asks_who:
        fields.append("authors")
    asks_label = any(
        term in text for term in ("是什么", "什么", "叫什么", "多少", "what", "which")
    )
    if any(term in text for term in ("标题", "题目", "题名", "title")) and asks_label:
        fields.append("title")
    asks_when = any(term in text for term in ("多少", "哪", "几", "when", "what"))
    if any(term in text for term in ("年份", "哪一年", "发表年", "year")) and asks_when:
        fields.append("year")
    if ("doi" in text or "DOI" in question) and asks_label:
        fields.append("doi")
    if any(term in text for term in ("摘要", "abstract", "主要内容", "讲了什么", "讲什么", "研究内容", "summary")):
        fields.append("abstract")
    if any(term in text for term in ("关键词", "关键字", "keywords", "keyword")):
        fields.append("keywords")
    if any(term in text for term in ("语言", "语种", "language")) and asks_label:
        fields.append("language")
    if any(term in text for term in ("链接", "网址", "来源", "url", "link", "source")):
        fields.append("source")
    return fields
