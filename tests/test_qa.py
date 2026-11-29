"""任务 4.3 带依据问答：引用校验、依据不足、来源冲突与盒子隔离。

Retrieval is stubbed at the seam (`AnswerRetrieval.fetch`) except in the last test,
which runs the real task 4.2 pipeline — the seam is the only way material reaches an
answer, so proving the rules through it is what proves the task.
"""

from __future__ import annotations

import json

import pytest

from labbox.notes.models import new_note
from labbox.notes.store import NoteStore
from labbox.parsing import PaperStore, async_response, parse_pdf_bytes
from labbox.parsing.models import ErrorInfo, ProcessingStatus
from labbox.qa import (
    ANSWER_EVIDENCE_OUT_OF_BOX,
    BOX_CONTEXT_REQUIRED,
    CLAIM_KIND_SOURCE_MISMATCH,
    CLAIM_NOT_GROUNDED,
    CLAIM_NUMBER_UNSUPPORTED,
    CONFLICT_WARNING,
    DevExtractiveClient,
    GroundedAnswerService,
    GROUNDING_FAILED,
    NoteResolver,
    PaperSpanResolver,
    QARecord,
    QAStore,
    RetrievalBundle,
    RetrievedSource,
    SYNTHESIS_NEEDS_SOURCES,
    SUGGESTION_MASKED_AS_FACT,
    CITATION_QUOTE_NOT_IN_SOURCE,
    verbatim_quote,
)
from labbox.qa.client import AnswerDraft, AnswerRequest, ClaimDraft
from labbox.qa.errors import message_for
from labbox.qa.models import (
    KIND_BOX_RECORD,
    KIND_PAPER_FACT,
    KIND_SUGGESTION,
    KIND_SYNTHESIS,
    SOURCE_EXPERIMENT,
    SOURCE_NOTE,
    SOURCE_PAPER_SPAN,
)
from labbox.qa.sources import RetrievalBridge, sources_for_item
from labbox.qa.verify import GroundingSettings, gate_sources

BOX = "box-11111111-1111-1111-1111-111111111111"
OTHER = "box-22222222-2222-2222-2222-222222222222"
QUERY = "equilibrium adsorption capacity of the biochar in mg/g at pH 3"

TEXT_A = "Equilibrium adsorption capacity of the biochar reached 46.2 mg/g at pH 3 within 120 min."
TEXT_B = "Equilibrium adsorption capacity of the modified biochar was only 31.5 mg/g at pH 3 after 120 min."


@pytest.fixture
def papers():
    """Two parsed papers in one box, reporting different values for one measure."""

    store = PaperStore()
    for text, name in ((TEXT_A, "a.pdf"), (TEXT_B, "b.pdf")):
        store.add(parse_pdf_bytes(_pdf(text), box_id=BOX, file_name=name))
    return store


def _pdf(text: str) -> bytes:
    import make_samples

    return make_samples.build_pdf([[(text, 10.0, False)]])


def _span(store: PaperStore, index: int):
    return store.spans(BOX)[index]


def _source(store: PaperStore, index: int, **overrides) -> RetrievedSource:
    span = _span(store, index)
    data = {
        "source_type": SOURCE_PAPER_SPAN,
        "source_id": span.id,
        "box_id": BOX,
        "text": span.text,
        "matched_terms": ["biochar", "adsorption", "capacity", "mg/g", "ph", "3"],
        "score": 0.82,
        "paper_id": span.paper_id,
        "label": "Biochar adsorption study",
        "locator": "第 1 页",
        "page_start": span.page_start,
        "paragraph_index": span.paragraph_index,
        "snippet": span.text,
    }
    data.update(overrides)
    return RetrievedSource(**data)


def _bundle(sources, *, box_id=BOX, question=QUERY, **overrides) -> RetrievalBundle:
    data = {
        "box_id": box_id,
        "question": question,
        "sources": list(sources),
        "status": ProcessingStatus.COMPLETED,
        "min_relevance": 0.3,
    }
    data.update(overrides)
    return RetrievalBundle(**data)


class StubRetrieval:
    """Stands in for task 4.2: hands back one prepared bundle and records calls."""

    def __init__(self, bundle: RetrievalBundle) -> None:
        self.bundle = bundle
        self.calls: list[dict] = []

    def fetch(self, *, box_id, question, user_id=None, limit=None) -> RetrievalBundle:
        self.calls.append({"box_id": box_id, "question": question, "user_id": user_id})
        return self.bundle


class ScriptedClient:
    """A model that says exactly what the test tells it to say."""

    is_placeholder = False
    client_name = "scripted"

    def __init__(self, *drafts: AnswerDraft) -> None:
        self.drafts = list(drafts)
        self.requests: list[AnswerRequest] = []

    def answer(self, request: AnswerRequest) -> AnswerDraft:
        self.requests.append(request)
        if not self.drafts:
            return AnswerDraft()
        # A model that keeps producing the same draft repeats itself when the gate asks
        # for a correction; the queue's last entry is what it settles on.
        return self.drafts.pop(0) if len(self.drafts) > 1 else self.drafts[0]

    @property
    def attempts(self) -> int:
        return len(self.requests)


def _draft(*claims, unanswered=()) -> AnswerDraft:
    return AnswerDraft(claims=list(claims), unanswered=list(unanswered))


def _fact(text, evidence_ids, quotes=None):
    return ClaimDraft(kind=KIND_PAPER_FACT, text=text, evidence_ids=list(evidence_ids),
                      quotes=list(quotes) if quotes is not None else [None] * len(evidence_ids))


def _service(papers, bundle, *drafts, notes=None, settings=None):
    client = ScriptedClient(*drafts)
    service = GroundedAnswerService(
        store=papers,
        client=client,
        notes=notes,
        retrieval=StubRetrieval(bundle),
        resolvers=[PaperSpanResolver(papers)] + ([NoteResolver(notes)] if notes else []),
        settings=settings,
    )
    return service, client


# --- 依据与引用 --------------------------------------------------------------


def test_every_citation_quotes_the_stored_span_and_points_at_its_page(papers):
    a = _source(papers, 0)
    service, _client = _service(
        papers,
        _bundle([a]),
        _draft(_fact(a.text, [a.source_id])),
    )

    result = service.ask(box_id=BOX, question=QUERY)
    record = result.record

    assert result.status is ProcessingStatus.COMPLETED
    assert record.answer_type == "box_qa"
    assert len(record.citations) == 1
    citation = record.citations[0]
    assert citation.evidence_id == a.source_id
    assert citation.paper_id == a.paper_id
    assert citation.page_start == 1
    # The number in the sentence is the number in the paper, and it is cited.
    assert "46.2 mg/g" in citation.quote
    assert citation.quote in _span(papers, 0).text
    assert citation.quote_is_verbatim is True
    assert "[1]" in record.answer
    assert record.verification.claims_kept == 1


def test_a_paraphrased_quote_is_intercepted_and_only_a_corrected_draft_is_saved(papers):
    a = _source(papers, 0)
    rewritten = "The biochar reached an uptake of 46.2 mg/g."  # same idea, not the paper's words
    service, client = _service(
        papers,
        _bundle([a]),
        _draft(_fact(rewritten, [a.source_id], [rewritten])),
        _draft(_fact(a.text, [a.source_id], [a.text])),
    )

    result = service.ask(box_id=BOX, question=QUERY)
    citation = result.record.citations[0]

    assert rewritten not in result.record.answer, "a quote the paper never wrote cannot be stored"
    assert client.attempts == 2
    assert "逐字" in client.requests[1].feedback
    assert citation.quote == a.text
    assert citation.quote in _span(papers, 0).text
    assert citation.quote_is_verbatim is True
    # The corrected draft answers the question, so the run completes — but the record
    # says the first draft was intercepted, and why.
    assert result.record.processing_status == "completed"
    assert result.record.verification.retry_used is True
    audit = "｜".join(result.record.verification.notes + result.record.warnings)
    assert message_for(CITATION_QUOTE_NOT_IN_SOURCE).rstrip("。") in audit


def test_a_claim_without_a_quote_is_cited_with_the_source_s_own_sentence(papers):
    a = _source(papers, 0)
    service, _client = _service(papers, _bundle([a]), _draft(_fact(a.text, [a.source_id])))

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.record.citations[0].quote in _span(papers, 0).text


def test_a_number_that_is_not_in_the_cited_source_is_refused(papers):
    a = _source(papers, 0)
    invented = "Equilibrium adsorption capacity of the biochar reached 78.9 mg/g at pH 3."
    service, client = _service(
        papers,
        _bundle([a]),
        _draft(_fact(invented, [a.source_id], [a.text])),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == GROUNDING_FAILED
    assert result.record.answer is None, "an intercepted answer must not be saved as a result"
    assert result.record.citations == []
    reasons = [item.reason for item in result.record.verification.claims_rejected]
    assert CLAIM_NUMBER_UNSUPPORTED in reasons
    assert client.attempts == 2, "the gate gives the model one corrected attempt before failing"


def test_a_claim_citing_nothing_never_reaches_the_answer(papers):
    a = _source(papers, 0)
    memory = "Biochars generally outperform activated carbon in dye removal."  # model knowledge
    service, _client = _service(
        papers, _bundle([a]), _draft(_fact(memory, []), _fact(a.text, [a.source_id]))
    )

    result = service.ask(box_id=BOX, question=QUERY)
    record = result.record

    reasons = [item.reason for item in record.verification.claims_rejected]
    assert CLAIM_NOT_GROUNDED in reasons
    assert memory not in record.answer
    assert record.processing_status == "partial"
    assert [claim.text for claim in record.claims] == [a.text]


def test_a_weak_hit_is_excluded_before_the_model_sees_it(papers):
    a = _source(papers, 0)
    incidental = _source(
        papers, 1, matched_terms=["ph"], score=0.05, text="The pH electrode was calibrated daily."
    )
    service, client = _service(
        papers, _bundle([a, incidental]), _draft(_fact(a.text, [a.source_id]))
    )

    result = service.ask(box_id=BOX, question=QUERY)

    shown = [source.source_id for source in client.requests[0].sources]
    assert incidental.source_id not in shown, "a near-miss must not be offered as material"
    assert incidental.source_id not in {c.evidence_id for c in result.record.citations}
    drops = {item.reason: item for item in result.record.verification.citations_dropped}
    assert "weak_relevance" in drops


def test_gate_sources_names_the_coverage_that_failed(papers):
    weak = _source(papers, 1, matched_terms=["ph"], text="The pH electrode was calibrated daily.")
    gated = gate_sources([weak], box_id=BOX, query=QUERY, settings=GroundingSettings())

    assert gated.usable == []
    assert gated.dropped[0].reason == "weak_relevance"
    assert gated.dropped[0].detail["query_coverage"] < 0.34


def test_insufficient_evidence_says_so_and_cites_nothing(papers):
    service, client = _service(papers, _bundle([]))

    result = service.ask(box_id=BOX, question="XPS 的氮1s 分峰面积比是多少？")
    record = result.record

    assert result.status is ProcessingStatus.COMPLETED, "nothing found is not the same as broken"
    assert record.citations == []
    assert record.processing_status == "completed"
    assert "在当前课题盒子的资料中未找到足够依据" in record.answer
    assert record.unanswered == [record.question]
    assert client.attempts == 0, "no material means no model call to invent from"


def test_partly_answerable_questions_report_what_stayed_unanswered(papers):
    a = _source(papers, 0)
    service, _client = _service(
        papers,
        _bundle([a]),
        _draft(_fact(a.text, [a.source_id]), unanswered=["盒内没有给出再生次数。"]),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.record.unanswered == ["盒内没有给出再生次数。"]
    assert "在当前课题盒子的资料中未找到足够依据" in result.record.answer
    assert result.record.processing_status == "partial"


# --- 三类说法 ----------------------------------------------------------------


def test_paper_fact_synthesis_and_suggestion_stay_distinguishable(papers):
    a, b = _source(papers, 0), _source(papers, 1)
    synthesis = ClaimDraft(
        kind=KIND_SYNTHESIS,
        text=f"{a.text} 同时，{b.text}",
        evidence_ids=[a.source_id, b.source_id],
        quotes=[a.text, b.text],
    )
    suggestion = ClaimDraft(
        kind=KIND_SUGGESTION,
        text="可以补充一组 45 °C 的对照实验。",
        evidence_ids=[],
        quotes=[],
    )
    service, _client = _service(
        papers, _bundle([a, b]), _draft(_fact(a.text, [a.source_id]), synthesis, suggestion)
    )

    result = service.ask(box_id=BOX, question=QUERY)
    kinds = [claim.kind for claim in result.record.claims]
    labels = [claim.kind_label for claim in result.record.claims]

    assert KIND_PAPER_FACT in kinds and KIND_SYNTHESIS in kinds and KIND_SUGGESTION in kinds
    assert {"论文事实", "综合归纳", "建议"} <= set(labels)
    assert result.record.citations[1].evidence_id in {a.source_id, b.source_id}


def test_a_synthesis_backed_by_one_source_is_not_allowed(papers):
    a = _source(papers, 0)
    claim = ClaimDraft(
        kind=KIND_SYNTHESIS,
        text=a.text,
        evidence_ids=[a.source_id],
        quotes=[a.text],
    )
    service, _client = _service(papers, _bundle([a]), _draft(claim))

    result = service.ask(box_id=BOX, question=QUERY)

    reasons = [item.reason for item in result.record.verification.claims_rejected]
    assert SYNTHESIS_NEEDS_SOURCES in reasons


def test_a_suggestion_worded_as_a_paper_conclusion_is_refused(papers):
    a = _source(papers, 0)
    masquerading = ClaimDraft(
        kind=KIND_SUGGESTION,
        text="因此本文证明该生物炭是最佳吸附剂。",
        evidence_ids=[a.source_id],
        quotes=[a.text],
    )
    service, _client = _service(
        papers, _bundle([a]), _draft(_fact(a.text, [a.source_id]), masquerading)
    )

    result = service.ask(box_id=BOX, question=QUERY)

    reasons = [item.reason for item in result.record.verification.claims_rejected]
    assert SUGGESTION_MASKED_AS_FACT in reasons
    assert "最佳吸附剂" not in result.record.answer


# --- 来源冲突 ----------------------------------------------------------------


def test_conflicting_values_are_both_shown_and_neither_is_declared_correct(papers):
    a, b = _source(papers, 0), _source(papers, 1)
    service, _client = _service(
        papers,
        _bundle([a, b]),
        _draft(_fact(a.text, [a.source_id])),
    )

    result = service.ask(box_id=BOX, question=QUERY)
    record = result.record
    text = record.answer

    assert record.conflicts and record.conflicts[0].unit == "mg/g"
    quoted = {value.value for value in record.conflicts[0].values}
    assert {"46.2", "31.5"} <= quoted
    assert "46.2 mg/g" in text and "31.5 mg/g" in text
    assert CONFLICT_WARNING in record.warnings
    assert "更可靠" not in text and "正确答案" not in text
    # Each side keeps its own citation, so the difference is walkable per paper.
    cited = {citation.evidence_id for citation in record.citations}
    assert cited == {a.source_id, b.source_id}


def test_a_claim_cannot_attribute_one_paper_s_number_to_the_other(papers):
    a, b = _source(papers, 0), _source(papers, 1)
    mislabelled = "Equilibrium adsorption capacity of the modified biochar reached 46.2 mg/g at pH 3."
    service, _client = _service(
        papers,
        _bundle([a, b]),
        _draft(_fact(mislabelled, [b.source_id], [mislabelled])),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    reasons = [item.reason for item in result.record.verification.claims_rejected]
    assert CLAIM_NUMBER_UNSUPPORTED in reasons
    assert mislabelled not in " ".join(claim.text for claim in result.record.claims)


# --- 非论文来源 --------------------------------------------------------------


def _note_source(note) -> RetrievedSource:
    """A note as task 4.2 would return it for the English question.

    `matched_terms` are the query's own tokens because 4.2 matched the Chinese note
    through its translated channel; the gate reads coverage from these, not by
    re-tokenizing the note text.
    """

    return RetrievedSource(
        source_type=SOURCE_NOTE,
        source_id=note.id,
        box_id=BOX,
        text=note.content,
        matched_terms=["biochar", "adsorption", "capacity", "mg/g", "ph", "3"],
        score=0.6,
        label=note.title,
        locator="实验条件备忘 · 第 1 段",
        paragraph_index=0,
        snippet=note.content,
        match_channel="translated",
    )


def _box_record(text, evidence_ids, quotes=None):
    return ClaimDraft(kind=KIND_BOX_RECORD, text=text, evidence_ids=list(evidence_ids),
                      quotes=list(quotes) if quotes is not None else [None] * len(evidence_ids))


def test_a_note_is_citable_through_source_ref_without_a_fake_paper(papers):
    notes = NoteStore()
    note = new_note(BOX, "这批生物炭的吸附实验都在 25 °C 下振荡 120 分钟完成。", title="实验条件备忘")
    notes.add(note)
    a = _source(papers, 0)
    note_source = _note_source(note)
    service, _client = _service(
        papers,
        _bundle([a, note_source]),
        _draft(_fact(a.text, [a.source_id]), _box_record(note.content, [note.id])),
        notes=notes,
        settings=GroundingSettings(min_query_coverage=0.2, min_matched_terms_without_phrase=1),
    )

    result = service.ask(box_id=BOX, question=QUERY)
    citation = next(c for c in result.record.citations if c.evidence_id == note.id)

    assert citation.paper_id is None, "a note is not a paper and must not borrow one's id"
    assert citation.source_ref.source_type == SOURCE_NOTE
    assert citation.source_ref.source_id == note.id
    assert citation.source_ref.box_id == BOX
    assert citation.source_ref.locator.endswith("第 1 段")
    assert citation.quote in note.content
    assert citation.is_paper_backed is False
    assert "【论文事实】" in result.record.answer
    assert "【盒内记录" in result.record.answer
    kinds = [claim.kind for claim in result.record.claims]
    assert KIND_BOX_RECORD in kinds


def test_a_note_quoted_as_a_paper_fact_is_refused_and_the_relabelled_draft_kept(papers):
    notes = NoteStore()
    note = new_note(BOX, "这批生物炭的吸附实验都在 25 °C 下振荡 120 分钟完成。", title="实验条件备忘")
    notes.add(note)
    a = _source(papers, 0)
    note_source = _note_source(note)
    service, client = _service(
        papers,
        _bundle([a, note_source]),
        _draft(_fact(note.content, [note.id])),
        _draft(_box_record(note.content, [note.id])),
        notes=notes,
        settings=GroundingSettings(min_query_coverage=0.2, min_matched_terms_without_phrase=1),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    assert client.attempts == 2
    assert "box_record" in client.requests[1].feedback
    assert "【论文事实】" not in result.record.answer, "a note is not paper evidence"
    assert [claim.kind for claim in result.record.claims] == [KIND_BOX_RECORD]
    assert result.record.citations[0].source_ref.source_type == SOURCE_NOTE
    assert message_for(CLAIM_KIND_SOURCE_MISMATCH).rstrip("。") in "｜".join(
        result.record.verification.notes + result.record.warnings
    )


def test_a_card_field_is_cited_by_the_span_that_supports_that_field():
    card_item = _CardItem(
        box_id=BOX,
        provenance={
            "experiment_info_id": "card-1",
            "paper_id": "paper-1",
            "experiment_name": "热解 600 °C",
            "field_key": "results[0]",
            "field_label": "平衡吸附量",
            "raw_value": "46.2 mg/g",
            "evidence_refs": [
                {
                    "evidence_id": "ev-1",
                    "paper_id": "paper-1",
                    "text": TEXT_A,
                    "page_start": 2,
                    "locator": "第 2 页",
                }
            ],
        },
    )

    units = sources_for_item(card_item, box_id=BOX)

    assert [unit.source_id for unit in units] == ["ev-1"], (
        "the citation must be the field's own evidence, not the card as a whole"
    )
    assert units[0].card.experiment_info_id == "card-1"
    assert units[0].card.locator() == "热解 600 °C · 平衡吸附量"
    assert units[0].text == TEXT_A


def test_the_real_retrieval_pipeline_cites_a_card_field_by_its_own_span(papers):
    from labbox.experiments.store import ExperimentStore
    from labbox.extraction.models import ExperimentInfo, StructuredValue

    span = _span(papers, 0)
    cards = ExperimentStore(papers=papers)
    cards.add(
        ExperimentInfo(
            id="card-1",
            box_id=BOX,
            paper_id=span.paper_id,
            name="热解 600 °C",
            results=[
                StructuredValue(
                    name="equilibrium_capacity",
                    raw_value="46.2",
                    unit="mg/g",
                    evidence_ids=[span.id],
                )
            ],
        )
    )
    client = ScriptedClient(_draft(_fact(span.text, [span.id])))
    service = GroundedAnswerService(store=papers, client=client, cards=cards)

    result = service.ask(box_id=BOX, question=QUERY)
    citation = next(
        c for c in result.record.citations if c.evidence_id == span.id
    )

    # The card was recalled through the span behind its field, so the citation names
    # the field and quotes the span — not the card's summarised "46.2".
    assert citation.source_ref.source_type == SOURCE_EXPERIMENT
    assert citation.source_ref.source_id == "card-1"
    assert citation.source_ref.locator == "热解 600 °C · 结果·equilibrium_capacity"
    assert citation.quote == span.text
    assert citation.quote in span.text


def test_a_card_field_without_quotable_evidence_is_reported_not_invented(papers):
    empty_card = RetrievedSource(
        source_type=SOURCE_EXPERIMENT,
        source_id="card-1",
        box_id=BOX,
        text="",
        score=0.9,
    )
    service, client = _service(papers, _bundle([empty_card]))

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.record.citations == []
    assert client.attempts == 0
    assert "未找到足够依据" in result.record.answer


class _CardItem:
    """The smallest `RetrievedItem` shape 4.2 produces for an experiment card."""

    def __init__(self, *, box_id: str, provenance: dict) -> None:
        self.box_id = box_id
        self.source_type = SOURCE_EXPERIMENT
        self.source_object_id = provenance["experiment_info_id"]
        self.relevance = 0.75
        self.snippet = provenance["raw_value"]
        self.provenance = provenance
        self.evidence_ids = [ref["evidence_id"] for ref in provenance["evidence_refs"]]
        self.matched_terms = ["adsorption", "mg/g"]
        self.match_channel = "original"


# --- 盒子隔离 ----------------------------------------------------------------


def test_a_missing_box_context_is_refused_before_anything_is_read(papers):
    service, client = _service(papers, _bundle([]))

    result = service.ask(box_id="", question=QUERY)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == BOX_CONTEXT_REQUIRED
    assert result.record is None, "an unscoped answer cannot be attributed to a box later"
    assert client.attempts == 0


def test_material_tagged_with_another_box_never_reaches_the_prompt(papers):
    foreign = _source(papers, 0, box_id=OTHER, source_id="span-from-other-box")
    a = _source(papers, 0)
    service, client = _service(
        papers,
        _bundle([foreign, a]),
        _draft(_fact(a.text, [a.source_id])),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    assert foreign.source_id not in [source.source_id for source in client.requests[0].sources]
    assert foreign.source_id not in {c.evidence_id for c in result.record.citations}


def test_an_evidence_id_the_box_does_not_hold_voids_the_whole_answer(papers):
    a = _source(papers, 0)
    foreign_paper = _source(
        papers, 1, source_id="span-in-another-box", paper_id="paper-in-another-box"
    )
    service, client = _service(
        papers,
        _bundle([a, foreign_paper]),
        _draft(
            _fact(a.text, [a.source_id]),
            _fact(foreign_paper.text, [foreign_paper.source_id]),
        ),
    )

    result = service.ask(box_id=BOX, question=QUERY)
    record = result.record

    # Contract 10: the answer is not adopted at all, rather than patched by deleting
    # the contaminated sentence — and the retry is offered with that explanation.
    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == ANSWER_EVIDENCE_OUT_OF_BOX
    assert client.attempts == 2, "the model gets one chance to drop the foreign reference"
    assert record.answer is None
    assert record.citations == []
    assert foreign_paper.text not in (record.answer or "")
    assert foreign_paper.source_id not in {c.evidence_id for c in record.citations}
    assert ANSWER_EVIDENCE_OUT_OF_BOX in {
        item.detail.get("code") for item in record.verification.citations_dropped
    }


def test_a_drifted_source_the_answer_never_used_does_not_fail_the_answer(papers):
    a = _source(papers, 0)
    # Tagged as this box, but the store cannot place it here: index drift. The answer
    # below never cites it, so it is an audit note, not a reason to withhold the answer.
    drifted = _source(papers, 1, source_id="span-the-store-cannot-place")
    service, _client = _service(
        papers,
        _bundle([a, drifted]),
        _draft(_fact(a.text, [a.source_id])),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    # Audit trail, not a refusal: the answer stands, and the drift is surfaced as a
    # warning (which makes the run `partial` instead of `completed`).
    assert result.status is ProcessingStatus.PARTIAL
    assert result.record.answer and result.error is None
    assert drifted.source_id not in {c.evidence_id for c in result.record.citations}
    assert ANSWER_EVIDENCE_OUT_OF_BOX in {
        item.detail.get("code") for item in result.record.verification.citations_dropped
    }


def test_a_stored_answer_is_only_readable_through_its_own_box(papers):
    a = _source(papers, 0)
    service, _client = _service(papers, _bundle([a]), _draft(_fact(a.text, [a.source_id])))
    records = QAStore()
    result = service.ask(box_id=BOX, question=QUERY, records=records)

    assert records.get(result.record.id, box_id=BOX) is result.record
    assert records.get(result.record.id, box_id=OTHER) is None
    with pytest.raises(ValueError) as refused:
        records.require(result.record.id, box_id=OTHER)
    assert refused.value.code == "CROSS_BOX_REFERENCE"


# --- 上游失败与响应形状 ------------------------------------------------------


def test_a_failed_retrieval_is_not_returned_as_an_empty_answer(papers):
    bundle = _bundle(
        [],
        status=ProcessingStatus.FAILED,
        error=ErrorInfo(
            code="RETRIEVAL_SOURCE_UNAVAILABLE",
            message="论文片段索引暂不可用，本次未能确认全部出处。",
            retryable=True,
        ),
    )
    service, client = _service(papers, bundle)

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == "RETRIEVAL_SOURCE_UNAVAILABLE"
    assert result.record.citations == []
    assert result.record.answer is None
    assert client.attempts == 0


def test_a_model_outage_fails_instead_of_answering_from_memory(papers):
    class BrokenClient:
        client_name = "broken"

        def answer(self, request):
            raise RuntimeError("provider returned 503 with a body nobody should see")

    a = _source(papers, 0)
    service = GroundedAnswerService(
        store=papers,
        client=BrokenClient(),
        retrieval=StubRetrieval(_bundle([a])),
        resolvers=[PaperSpanResolver(papers)],
    )

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == "QA_ANSWER_CLIENT_UNAVAILABLE"
    assert result.error.retryable is True
    assert "503" not in json.dumps(result.error.to_dict(), ensure_ascii=False)


def test_a_draft_the_gate_refuses_completely_is_a_recognisable_failure(papers):
    a = _source(papers, 0)
    service, client = _service(
        papers,
        _bundle([a]),
        _draft(_fact("所有生物炭的吸附量都超过 100 mg/g。", [a.source_id], ["100 mg/g"])),
        _draft(_fact("所有生物炭的吸附量都超过 100 mg/g。", [a.source_id], ["100 mg/g"])),
    )

    result = service.ask(box_id=BOX, question=QUERY)

    assert client.attempts == 2, "the retry carries the gate's reasons back to the model"
    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == GROUNDING_FAILED
    assert result.error.details["reasons"]
    assert result.record.verification.retry_used is True


def test_the_record_and_envelope_keep_the_contract_shape(papers):
    a = _source(papers, 0)
    service, _client = _service(papers, _bundle([a]), _draft(_fact(a.text, [a.source_id])))

    record = service.ask(box_id=BOX, question=QUERY).record
    payload = record.to_dict()

    assert list(payload)[:11] == [
        "id",
        "schema_version",
        "box_id",
        "question",
        "answer",
        "answer_type",
        "citations",
        "processing_status",
        "error",
        "created_at",
        "completed_at",
    ]
    assert payload["schema_version"] == "1.0"
    assert payload["error"] is None and payload["unanswered"] == []
    assert set(payload["citations"][0]) == {
        "evidence_id",
        "paper_id",
        "quote",
        "page_start",
        "relevance",
        "source_ref",
        "section",
        "paragraph_index",
        "quote_is_verbatim",
    }
    assert QARecord.from_dict(payload).to_dict() == payload

    envelope = async_response(service.ask(box_id=BOX, question=QUERY), request_id="req-1")
    assert set(envelope) == {"request_id", "processing_status", "data", "warnings", "error"}
    assert envelope["request_id"] == "req-1"
    assert envelope["error"] is None
    assert envelope["data"]["qa"]["box_id"] == BOX


def test_relevance_is_only_filled_when_the_search_scored_the_hit(papers):
    a = _source(papers, 0, score=None)
    service, _client = _service(papers, _bundle([a]), _draft(_fact(a.text, [a.source_id])))

    result = service.ask(box_id=BOX, question=QUERY)

    assert result.record.citations[0].relevance is None
    assert result.record.verification.relevance_is_not_confidence is True


# --- the 4.2 seam ------------------------------------------------------------


def test_the_bridge_turns_4_2_items_into_units_and_reports_the_rest(papers):
    bridge = RetrievalBridge(papers=papers)

    bundle = bridge.fetch(box_id=BOX, question=QUERY, limit=5)

    assert bridge.calls == [(BOX, QUERY)]
    assert bundle.failed is False
    # 4.2 ranks by relevance, so the order is its to decide; both spans must be there.
    assert {source.source_id for source in bundle.sources} == {_span(papers, i).id for i in (0, 1)}
    first = bundle.sources[0]
    assert first.text == next(_span(papers, i).text for i in (0, 1) if _span(papers, i).id == first.source_id)
    assert first.score == pytest.approx(bundle.result.items[0].relevance)
    assert 0.0 <= first.score <= 1.0
    assert bundle.counts["returned_by_source"] == {"paper_span": 2}
    assert "实验卡片不可用" in " ".join(bundle.warnings)


def test_verbatim_quote_returns_the_original_characters_not_a_folded_copy():
    text = "Batch tests reached 46.2 mg/g  at pH 3."

    assert verbatim_quote(text, "reached 46.2 mg/g at pH 3") == "reached 46.2 mg/g  at pH 3"
    assert verbatim_quote(text, "reached 46 mg/g at pH 3") is None


def test_the_dev_client_cannot_word_a_sentence_the_box_does_not_contain(papers):
    service = GroundedAnswerService(
        store=papers,
        client=DevExtractiveClient(),
        retrieval=StubRetrieval(_bundle([_source(papers, 0)])),
        resolvers=[PaperSpanResolver(papers)],
    )

    result = service.ask(box_id=BOX, question=QUERY)

    for claim in result.record.claims:
        assert claim.text in _span(papers, 0).text
    assert result.record.client_kind == "dev_extractive"
    assert any("占位客户端" in warning for warning in result.record.warnings)
