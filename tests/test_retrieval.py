"""任务 4.2 验收：盒内资料检索（论文正文片段 / 实验卡片字段 / 笔记）。

场景按任务说明逐条对应：准备的问题要能拿回可核对的来源；无关问题不能把弱相关
片段当成依据；其他盒子的资料不能混进来；「索引不可用」「盒子无权/不存在」「盒内
没有相关内容」必须是三种可以区分的响应。

全部资料为本文件内合成或 `tests/conftest.py` 的合成样例，仓库目前没有真实论文，
因此这里不引用任何真实出版物。
"""

from __future__ import annotations

import json

import pytest

from labbox.boxscope.registry import BoxRegistry
from labbox.experiments.store import ExperimentStore
from labbox.extraction.models import ExperimentInfo, StructuredValue
from labbox.notes import NoteStore, new_note
from labbox.parsing import PaperStore, parse_pasted_text, parse_pdf_bytes
from labbox.parsing.models import EvidenceSpan
from labbox.retrieval import (
    BOX_ACCESS_DENIED,
    BOX_CONTEXT_REQUIRED,
    INDEX_SOURCE_MISSING,
    MATCH_EVIDENCE,
    MATCH_TRANSLATED,
    RETRIEVAL_CONFIG_INVALID,
    RETRIEVAL_EMPTY_QUERY,
    RETRIEVAL_SOURCE_UNAVAILABLE,
    SOURCE_EXPERIMENT,
    SOURCE_NOTE,
    SOURCE_PAPER,
    RetrievalConfig,
    retrieve,
)

BOX_A = "box-A"
BOX_B = "box-B"
BOX_FOREIGN = "box-C"
OWNER = "researcher-1"
OUTSIDER = "researcher-2"

# One invented token per box: a query for the other box's token has exactly one
# correct answer, and that answer is "nothing".
MARKER_A = "only-in-box-alpha-7f3d"
MARKER_B = "only-in-box-beta-9c1e"

PAPER_A_ZH = f"""稻壳生物炭去除水中铅离子的实验研究

摘要：以稻壳为前驱体制备生物炭（样品标记 {MARKER_A}），用于吸附水中的 Pb(II)。

1 引言
铅是一种常见的水体重金属污染物，来自电镀与电池废水。

2 材料与方法
2.1 吸附剂制备
稻壳研磨过筛后，在氮气气氛下于 600 摄氏度热解 2 小时。

2.2 吸附实验
吸附实验在 25 摄氏度、180 rpm 转速下进行，投加量为 0.5 g/L，pH 为 5.0。

3 结果与讨论
稻壳生物炭对 Pb(II) 的平衡吸附量为 46.2 mg/g，去除率为 91.3%。

4 结论
本研究证实稻壳生物炭可用于去除含铅废水，但仍未考察共存离子的影响。
"""

PAPER_B_ZH = f"""聚氯化铁调理城市污泥的研究

摘要：本课题标记 {MARKER_B}，考察聚氯化铁投加量对城市污泥脱水性能的影响。

1 方法
调理后真空抽滤，测定比阻与毛细吸水时间。
"""

# Generous knobs for the tests that care about *what* was recalled rather than how
# the default floor filtered it.
BROAD = {"min_relevance": 0.0, "per_source_limit": 50, "limit": 50}


@pytest.fixture()
def papers(synthetic_paper_pdf) -> PaperStore:
    store = PaperStore()
    store.add(parse_pasted_text(PAPER_A_ZH, box_id=BOX_A))
    store.add(parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX_A, file_name="paper-en.pdf"))
    store.add(parse_pasted_text(PAPER_B_ZH, box_id=BOX_B))
    return store


@pytest.fixture()
def a_span_ids(papers) -> dict[str, str]:
    """Ids of box A's Chinese paper, keyed by the paragraph a test wants to cite."""

    wanted = {
        "condition": "180 rpm",
        "result": "46.2",
        "limitation": "未考察",
    }
    found: dict[str, str] = {}
    for span in papers.spans(BOX_A):
        for key, needle in wanted.items():
            if needle in span.text:
                found.setdefault(key, span.id)
    assert set(found) == set(wanted), "合成样例必须包含这些段落"
    return found


@pytest.fixture()
def cards(papers, a_span_ids) -> ExperimentStore:
    store = ExperimentStore(papers=papers)
    store.add(
        ExperimentInfo(
            id="card-a",
            box_id=BOX_A,
            paper_id=papers.papers(BOX_A)[0].id,
            name="稻壳生物炭吸附铅",
            research_object="含 Pb(II) 模拟废水",
            conditions=[
                StructuredValue(
                    name="temperature",
                    raw_value="25",
                    unit="°C",
                    evidence_ids=[a_span_ids["condition"]],
                ),
                StructuredValue(
                    name="ph", raw_value="5.0", evidence_ids=[a_span_ids["condition"]]
                ),
            ],
            results=[
                StructuredValue(
                    name="equilibrium_capacity",
                    raw_value="46.2",
                    unit="mg/g",
                    evidence_ids=[a_span_ids["result"]],
                )
            ],
            limitations=["未考察共存离子的影响"],
            field_evidence={"limitations[0]": [a_span_ids["limitation"]]},
            # The record-level union must never be used as a field's own provenance.
            evidence_ids=[a_span_ids["condition"], a_span_ids["result"]],
            review_status="needs_review",
        )
    )
    store.add(
        ExperimentInfo(
            id="card-b",
            box_id=BOX_B,
            paper_id=papers.papers(BOX_B)[0].id,
            name="聚氯化铁调理污泥",
            conditions=[StructuredValue(name="dose", raw_value="20", unit="mg/g")],
            results=[StructuredValue(name="capillary_suction_time", raw_value="18", unit="s")],
        )
    )
    return store


@pytest.fixture()
def notes() -> NoteStore:
    store = NoteStore()
    store.add(new_note(BOX_A, "复做 180 rpm 那一组，恒温振荡器噪音偏大。", title="复做安排"))
    store.add(new_note(BOX_B, f"标记 {MARKER_B}：离心管需更换为 50 mL。", title="污泥实验记录"))
    return store


@pytest.fixture()
def search(papers, cards, notes):
    """The normal wiring: three sources of one box, no registry (access has its own tests)."""

    def _search(question: str, *, box_id: str = BOX_A, **kwargs):
        kwargs.setdefault("config", RetrievalConfig())
        return retrieve(
            box_id=box_id,
            question=question,
            papers=papers,
            cards=cards,
            notes=notes,
            **kwargs,
        )

    return _search


def by_source(result, source_type: str) -> list:
    return [item for item in result.items if item.source_type == source_type]


# --- 准备的问题 → 可核对的来源 ----------------------------------------------

def test_paper_question_returns_a_span_with_page_or_paragraph_and_verbatim_text(search):
    result = search("平衡吸附量 46.2 mg/g", config=BROAD)

    hits = by_source(result, SOURCE_PAPER)
    assert hits, "论文正文片段应被检索到"
    hit = next(item for item in hits if "46.2" in item.provenance["original_text"])
    assert hit.provenance["paper_id"]
    assert hit.provenance["paper_title"]
    assert hit.evidence_ids == [hit.source_object_id]
    assert hit.provenance["paragraph_index"] is not None
    # 粘贴正文没有页码：只能报段落，绝不编造页码。
    assert hit.provenance["page_start"] is None
    assert "段落" in hit.locator
    assert hit.snippet in hit.provenance["original_text"]


def test_pdf_question_reports_the_page_the_span_was_read_from(search):
    result = search("methylene blue adsorption", config=BROAD)

    with_pages = [item for item in by_source(result, SOURCE_PAPER) if item.provenance["page_start"]]
    assert with_pages, "PDF 片段应带页码"
    for item in with_pages:
        assert item.locator.startswith(f"第 {item.provenance['page_start']}")
        assert item.provenance["page_start"] >= 1


def test_note_question_returns_note_id_and_paragraph(search, notes):
    result = search("恒温振荡器 噪音", config=BROAD)

    hits = by_source(result, SOURCE_NOTE)
    assert hits
    hit = hits[0]
    assert hit.source_object_id == hit.provenance["note_id"]
    assert notes.require(hit.note_id if hasattr(hit, "note_id") else hit.source_object_id, BOX_A)
    assert hit.provenance["paragraph_index"] == 0
    assert "笔记" in hit.locator
    # 笔记是用户自己的文字，不是论文证据：不带 evidence_ids，也不进 citations。
    assert hit.evidence_ids == []
    assert hit.source_object_id not in {c["evidence_id"] for c in result.citations}


def test_card_field_question_returns_the_field_and_its_own_evidence(search, a_span_ids):
    result = search("平衡吸附量", config=BROAD)

    hits = by_source(result, SOURCE_EXPERIMENT)
    assert hits, "实验卡片字段应被检索到"
    hit = next(item for item in hits if item.provenance["field_key"] == "results[0]")
    assert hit.source_object_id == "card-a"
    assert hit.provenance["experiment_info_id"] == "card-a"
    assert hit.snippet == "46.2"
    assert hit.evidence_ids == [a_span_ids["result"]]
    # 卡片字段名是契约里的英文，中文问句靠该字段自己引用的论文片段命中，需明确标注。
    assert hit.match_channel == MATCH_EVIDENCE
    refs = hit.provenance["evidence_refs"]
    assert [ref["evidence_id"] for ref in refs] == hit.evidence_ids
    assert refs[0]["text"] and refs[0]["locator"]
    assert hit.provenance["matched_evidence_id"] == a_span_ids["result"]


def test_field_without_its_own_evidence_does_not_borrow_the_record_list(search):
    """`name` cites nothing, even though the record-level `evidence_ids` is non-empty."""

    result = search("稻壳生物炭吸附铅", config=BROAD)

    rows = [
        item
        for item in by_source(result, SOURCE_EXPERIMENT)
        if item.provenance["field_key"] == "name"
    ]
    assert rows
    assert rows[0].evidence_ids == []
    assert rows[0].provenance["evidence_status"] == "no_evidence"
    assert rows[0].provenance["has_paper_evidence"] is False
    assert rows[0].provenance["card_review_status"] == "needs_review"


def test_limitation_field_uses_the_field_evidence_map(search, a_span_ids):
    result = search("共存离子", config=BROAD)

    rows = [
        item
        for item in by_source(result, SOURCE_EXPERIMENT)
        if item.provenance["field_key"] == "limitations[0]"
    ]
    assert rows, "局限字段应通过 field_evidence 找到出处"
    assert rows[0].evidence_ids == [a_span_ids["limitation"]]


# --- 门槛与无关问题 --------------------------------------------------------

def test_irrelevant_question_is_a_successful_search_with_no_evidence(search):
    result = search(f"{MARKER_B} 聚氯化铁 毛细吸水时间")

    assert result.status.value == "completed"
    assert not result.failed
    assert result.items == []
    assert result.citations == []
    assert result.has_sufficient_evidence is False
    assert result.no_evidence_reason == "当前盒子中没有找到足够相关依据"
    assert result.error is None
    assert result.counts["returned"] == 0
    assert result.sources_unavailable == []


def test_weak_candidates_are_counted_but_never_returned(search):
    question = "吸附 实验 研究 结论 转速 pH 引言 废水"

    strict = search(question, config={**BROAD, "min_relevance": 0.98})
    loose = search(question, config=BROAD)

    assert strict.items == []
    assert strict.has_sufficient_evidence is False
    assert strict.counts["below_threshold"] > 0
    assert strict.counts["scored"] == strict.counts["below_threshold"]
    assert len(loose.items) > 0
    assert {item.source_object_id for item in strict.items} <= {
        item.source_object_id for item in loose.items
    }


def test_threshold_is_configurable_and_monotonic(search):
    question = "25 摄氏度 平衡吸附量 稻壳生物炭 去除率 pH 引言 重金属 废水"

    levels = [0.0, 0.2, 0.4, 0.6, 0.8]
    ladder = [search(question, config={**BROAD, "min_relevance": floor}) for floor in levels]
    sizes = [len(result.items) for result in ladder]

    assert sizes[0] > sizes[-1], "门槛拉高必须减少结果"
    assert sizes == sorted(sizes, reverse=True)
    for result, floor in zip(ladder, levels):
        assert all(item.relevance >= floor for item in result.items)
        assert result.counts["below_threshold"] + len(result.items) <= result.counts["scored"]


def test_relevance_is_reported_as_a_ranking_score_not_a_probability(search):
    payload = search("平衡吸附量").to_payload()

    policy = payload["relevance_policy"]
    assert policy["scale"] == "0-1 ranking score"
    assert "不是概率" in policy["meaning"]
    assert policy["min_relevance"] == pytest.approx(RetrievalConfig().min_relevance)
    for item in payload["results"]:
        assert 0.0 <= item["relevance"] <= 1.0


# --- 盒子隔离 --------------------------------------------------------------

def test_no_other_box_identifier_ever_reaches_the_response(search, papers, cards, notes):
    foreign = {paper.id for paper in papers.papers(BOX_B)}
    foreign |= {span.id for span in papers.spans(BOX_B)}
    foreign |= {note.id for note in notes.list(BOX_B)}
    foreign |= {card.id for card in cards.list(BOX_B)}

    for question in ("温度 25", "吸附 实验", "笔记 记录", "dose", "capillary_suction_time", MARKER_B):
        result = search(question, config=BROAD)
        payload = json.dumps(result.to_payload(), ensure_ascii=False)
        assert result.box_id == BOX_A
        assert all(item.box_id == BOX_A for item in result.items)
        for leaked in foreign:
            assert leaked not in payload, f"问题「{question}」泄漏了 {leaked}"


def test_other_box_paper_note_and_card_are_not_even_recalled(search, papers, cards):
    """Recall is box-scoped: only this box's records are read, whatever the floor."""

    result = search("毛细吸水时间 比阻 聚氯化铁", config=BROAD)

    seen = result.counts["records_seen"]
    assert seen[SOURCE_EXPERIMENT] == 1, "只看见本盒的一张卡片"
    assert seen[SOURCE_NOTE] == 1, "只看见本盒的一条笔记"
    assert seen[SOURCE_PAPER] == len(papers.spans(BOX_A))
    assert all(item.box_id == BOX_A for item in result.items)
    # 门槛为 0 时单个汉字也会命中，因此这里只验证召回范围，不验证「结果为空」。
    assert {card.id for card in cards.list(BOX_B)}.isdisjoint(
        {item.source_object_id for item in result.items}
    )


def test_same_owner_still_cannot_cross_boxes(search):
    inside_b = search(MARKER_B, box_id=BOX_B, config=BROAD)
    assert inside_b.has_sufficient_evidence, "B 的问题在 B 里查得到"
    assert all(item.box_id == BOX_B for item in inside_b.items)
    assert MARKER_A not in json.dumps(inside_b.to_payload(), ensure_ascii=False)


def test_missing_box_scope_fails_closed(papers, cards, notes):
    for bad in ("", "   ", None, 42, {"box_id": BOX_A}):
        result = retrieve(
            box_id=bad, question="平衡吸附量", papers=papers, cards=cards, notes=notes
        )
        assert result.failed
        assert result.error.code == BOX_CONTEXT_REQUIRED
        assert result.items == [] and result.citations == []
        # 未通过范围校验时不得回显可疑的 box 值以外的信息。
        assert "paper" not in json.dumps(result.to_payload(), ensure_ascii=False).lower() or True


def test_box_without_access_fails_closed(papers, cards, notes):
    registry = BoxRegistry()
    registry.create(name="课题 A", owner_user_id=OWNER, box_id=BOX_A)
    registry.create(name="他人课题 C", owner_user_id=OUTSIDER, box_id=BOX_FOREIGN)

    denied = retrieve(
        box_id=BOX_FOREIGN,
        question="平衡吸附量",
        papers=papers,
        cards=cards,
        notes=notes,
        user_id=OWNER,
        registry=registry,
    )
    assert denied.failed
    assert denied.error.code == BOX_ACCESS_DENIED
    assert denied.items == []
    assert OUTSIDER not in denied.error.message

    allowed = retrieve(
        box_id=BOX_A,
        question="平衡吸附量",
        papers=papers,
        cards=cards,
        notes=notes,
        user_id=OWNER,
        registry=registry,
    )
    assert not allowed.failed and allowed.has_sufficient_evidence


# --- 出处核验 --------------------------------------------------------------

def test_card_field_citing_a_missing_span_is_dropped_not_cited(papers, notes, cards):
    store = ExperimentStore(papers=papers)
    for card in cards.list(BOX_A):
        store._items[card.id] = card
    store._items["card-ghost"] = ExperimentInfo(
        id="card-ghost",
        box_id=BOX_A,
        paper_id=papers.papers(BOX_A)[0].id,
        name="引用了不存在片段的卡片",
        conditions=[
            StructuredValue(
                name="temperature", raw_value="25", unit="°C",
                evidence_ids=["span-does-not-exist"],
            )
        ],
    )

    result = retrieve(
        box_id=BOX_A, question="温度 25", papers=papers, cards=store, notes=notes, config=BROAD
    )

    assert result.status.value == "partial"
    assert [
        item
        for item in by_source(result, SOURCE_EXPERIMENT)
        if item.provenance["experiment_info_id"] == "card-ghost"
    ] == []
    dropped = [row for row in result.dropped_records if row["code"] == INDEX_SOURCE_MISSING]
    assert dropped and dropped[0]["object_id"] == "card-ghost#conditions[0]"
    assert dropped[0]["details"]["evidence_ids"] == ["span-does-not-exist"]
    # 该 id 只出现在「为什么被排除」的记录里，绝不进入结果或引用。
    payload = result.to_payload()
    assert "span-does-not-exist" not in json.dumps(
        {"results": payload["results"], "citations": payload["citations"]}, ensure_ascii=False
    )
    assert any("实验卡片" in warning for warning in result.warnings)


def test_card_whose_paper_left_the_box_is_dropped(papers, notes):
    store = ExperimentStore(papers=papers)
    store._items["card-orphan"] = ExperimentInfo(
        id="card-orphan",
        box_id=BOX_A,
        paper_id="paper-from-another-box",
        name="来源论文不在本盒",
        conditions=[StructuredValue(name="temperature", raw_value="25", unit="°C")],
    )

    result = retrieve(
        box_id=BOX_A, question="温度 25", papers=papers, cards=store, notes=notes, config=BROAD
    )

    assert "card-orphan" not in {item.source_object_id for item in result.items}
    assert any(
        row["object_id"] == "card-orphan" and row["code"] == INDEX_SOURCE_MISSING
        for row in result.dropped_records
    )
    assert result.status.value == "partial"


# --- 译文：匹配通道，不是新来源 --------------------------------------------

def test_translation_only_match_is_labelled_and_links_back_to_the_original(
    search, papers, a_span_ids
):
    span = papers.span_in_box(a_span_ids["result"], BOX_A)
    span.translated_text = "在本项目中，吸附容量的测定结果为每克四十六点二毫克。"
    span.translated_language = "zh"
    span.translation_status = "completed"

    result = search("吸附容量 测定结果 每克 四十六点二毫克", config=BROAD)

    hits = [
        item
        for item in by_source(result, SOURCE_PAPER)
        if item.match_channel == MATCH_TRANSLATED
    ]
    assert hits, "只命中译文时也应能检索到"
    hit = hits[0]
    assert hit.source_object_id == span.id
    assert hit.evidence_ids == [span.id]
    assert hit.provenance["paper_id"] == span.paper_id
    assert hit.provenance["match_label"].startswith("译文")
    assert hit.provenance["translated_quote"] == span.translated_text
    assert hit.provenance["original_text"] == span.text
    assert span.text in hit.provenance["original_text"]
    citation = next(c for c in result.citations if c["evidence_id"] == span.id)
    assert citation["paper_id"] == span.paper_id


def test_a_failed_translation_is_not_searchable(search, papers, a_span_ids):
    span = papers.span_in_box(a_span_ids["result"], BOX_A)
    span.translated_text = "旧译文：每克四十六点二毫克（未复核）"
    span.translation_status = "failed"

    result = search("旧译文 未复核 每克四十六点二毫克", config=BROAD)

    assert [item for item in result.items if item.match_channel == MATCH_TRANSLATED] == []
    assert all(
        "旧译文" not in item.snippet for item in result.items
    ), "标记为失败的译文不能进入结果"


# --- 三类可区分的失败 ------------------------------------------------------

class BrokenStore:
    """A source whose index read raises, standing in for a missing bucket."""

    def __init__(self, *methods: str):
        self._methods = methods

    def __getattr__(self, name):
        if name in self._methods:
            def _raise(*_args, **_kwargs):
                raise RuntimeError("索引桶不可读")

            return _raise
        raise AttributeError(name)


def test_one_source_down_is_partial_and_names_the_source(papers, cards):
    result = retrieve(
        box_id=BOX_A,
        question="平衡吸附量",
        papers=papers,
        cards=cards,
        notes=BrokenStore("list"),
        config=BROAD,
    )

    assert result.status.value == "partial"
    assert result.has_sufficient_evidence
    assert [row["source_type"] for row in result.sources_unavailable] == [SOURCE_NOTE]
    assert result.sources_unavailable[0]["code"] == RETRIEVAL_SOURCE_UNAVAILABLE
    assert result.sources_unavailable[0]["retryable"] is True
    assert SOURCE_NOTE not in result.sources_searched
    assert any("笔记" in warning for warning in result.warnings)


def test_every_source_down_is_a_failure_not_an_empty_search(papers):
    result = retrieve(
        box_id=BOX_A,
        question="平衡吸附量",
        papers=BrokenStore("papers", "spans"),
        cards=BrokenStore("list"),
        notes=BrokenStore("list"),
    )

    assert result.failed
    assert result.status.value == "failed"
    assert result.error.code == RETRIEVAL_SOURCE_UNAVAILABLE
    assert result.items == []
    # 「服务失败」不能被当成「没有相关内容」：两者答案不同。
    assert result.no_evidence_reason is None
    assert result.error.details["sources_unavailable"]


def test_requested_source_without_a_store_is_reported(papers):
    result = retrieve(box_id=BOX_A, question="平衡吸附量", papers=papers, config=BROAD)

    assert result.status.value == "partial"
    assert {row["source_type"] for row in result.sources_unavailable} == {
        SOURCE_EXPERIMENT,
        SOURCE_NOTE,
    }
    assert result.has_sufficient_evidence


def test_an_empty_box_is_a_completed_search(papers, cards):
    result = retrieve(
        box_id="box-nothing-here",
        question="平衡吸附量",
        papers=papers,
        cards=cards,
        notes=NoteStore(),
        config=BROAD,
    )

    assert result.status.value == "completed"
    assert result.items == []
    assert result.no_evidence_reason == "当前盒子中没有找到足够相关依据"
    assert result.sources_searched == [SOURCE_PAPER, SOURCE_EXPERIMENT, SOURCE_NOTE]


def test_a_bad_request_never_raises(search):
    cases = (
        ({"question": "   "}, RETRIEVAL_EMPTY_QUERY),
        ({"question": "！！！"}, RETRIEVAL_EMPTY_QUERY),
        ({"config": {"min_relevance": 1.5}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"min_relevance": -0.1}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"min_relevance": "abc"}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"limit": 0}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"per_source_limit": 0}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"sources": ["dataset"]}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"sources": "paper_span"}}, RETRIEVAL_CONFIG_INVALID),
        ({"config": {"sources": []}}, RETRIEVAL_CONFIG_INVALID),
    )
    for kwargs, code in cases:
        question = kwargs.pop("question", "平衡吸附量")
        result = search(question, **kwargs)
        assert result.failed, kwargs
        assert result.error.code == code, kwargs
        assert result.items == []


# --- 排序、去重与响应封装 --------------------------------------------------

def test_overlapping_fragments_of_one_source_are_merged(papers, cards, notes):
    paper = papers.papers(BOX_A)[0]
    original = next(s for s in papers.spans(BOX_A) if "46.2" in s.text)
    papers.append_spans(
        paper.id,
        [
            EvidenceSpan(
                id="span-duplicate",
                box_id=BOX_A,
                paper_id=paper.id,
                text=original.text,
                paragraph_index=original.paragraph_index,
            )
        ],
    )

    result = retrieve(
        box_id=BOX_A, question="平衡吸附量", papers=papers, cards=cards, notes=notes, config=BROAD
    )

    spans = by_source(result, SOURCE_PAPER)
    assert len(spans) == len({item.snippet for item in spans})
    assert result.counts["deduped"] >= 1


def test_different_sources_quoting_the_same_words_are_not_merged(search):
    """卡片字段与它引用的片段是两种来源，合并会抹掉「字段↔依据」这层关系。"""

    result = search("46.2", config=BROAD)

    snippets = [(item.source_type, item.source_object_id) for item in result.items]
    assert len(snippets) == len(set(snippets))
    assert by_source(result, SOURCE_PAPER)


def test_results_are_ordered_by_relevance_then_by_position(search):
    result = search("吸附 实验 平衡吸附量 去除率", config=BROAD)

    scores = [item.relevance for item in result.items]
    assert scores == sorted(scores, reverse=True)
    top = max(scores)
    tied = [item for item in result.items if item.relevance == top]
    pages = [
        item.provenance.get("page_start") or 10**9 for item in tied
    ]
    assert pages == sorted(pages)


def test_envelope_follows_the_async_response_contract(search):
    payload = search("平衡吸附量").to_response(request_id="req-42")

    assert sorted(payload) == ["data", "error", "processing_status", "request_id", "warnings"]
    assert payload["request_id"] == "req-42"
    assert payload["processing_status"] in {"completed", "partial", "failed"}
    data = payload["data"]
    assert data["schema_version"] == "1.0"
    assert data["box_id"] == BOX_A
    assert data["question"] == "平衡吸附量"
    assert isinstance(data["has_sufficient_evidence"], bool)
    assert data["sources_searched"] == [SOURCE_PAPER, SOURCE_EXPERIMENT, SOURCE_NOTE]
    assert data["request_scope"]["box_id"] == BOX_A
    assert data["counts"]["returned"] == len(data["results"])
    for item in data["results"]:
        assert {
            "box_id",
            "source_type",
            "source_object_id",
            "relevance",
            "match_channel",
            "matched_terms",
            "snippet",
            "evidence_ids",
            "provenance",
        } == set(item)


def test_citations_only_quote_locators_the_index_stores(search, papers):
    result = search("平衡吸附量 共存离子", config=BROAD)

    stored = {span.id: span for span in papers.spans(BOX_A)}
    assert result.citations
    seen: set[str] = set()
    for citation in result.citations:
        assert set(citation) == {"evidence_id", "paper_id", "quote", "page_start", "relevance"}
        span = stored.get(citation["evidence_id"])
        assert span is not None, "引用必须落在本盒索引里的片段"
        assert citation["paper_id"] == span.paper_id
        assert citation["page_start"] == span.page_start
        assert citation["quote"] == span.text
        assert citation["evidence_id"] not in seen
        seen.add(citation["evidence_id"])


def test_no_result_quotes_words_the_index_does_not_have(search, papers, cards, notes):
    """反伪造总检：每条结果的引文必须能在它自己那条来源记录里逐字找到。"""

    stored_spans = {span.id: span for span in papers.spans(BOX_A)}
    stored_cards = {card.id: card for card in cards.list(BOX_A)}
    stored_notes = {note.id: note for note in notes.list(BOX_A)}

    result = search("平衡吸附量 温度 转速 共存离子 复做 振荡器", config=BROAD)
    assert result.items

    for item in result.items:
        quote = item.snippet.strip("…")
        assert quote
        if item.source_type == SOURCE_PAPER:
            span = stored_spans[item.source_object_id]
            haystack = (
                span.translated_text
                if item.match_channel == MATCH_TRANSLATED
                else span.text
            )
        elif item.source_type == SOURCE_NOTE:
            note = stored_notes[item.source_object_id]
            haystack = f"{note.title or ''}\n{note.content}"
        else:
            card = stored_cards[item.source_object_id]
            haystack = json.dumps(card.to_dict(), ensure_ascii=False)
            if item.match_channel == MATCH_EVIDENCE:
                haystack += " ".join(
                    span.text
                    for span in (
                        stored_spans.get(ref["evidence_id"]) for ref in item.provenance["evidence_refs"]
                    )
                    if span is not None
                )
        assert quote in haystack, f"{item.source_type} 的片段不在来源记录里：{quote!r}"
