"""Task 4.1 验收场景：盒子资料隔离.

Six scenarios, one per acceptance case in the task brief, plus the integrity
rules the index enforces underneath them. Boxes are named `box-A` / `box-B` so a
failure reads as "A saw B" rather than as a uuid.
"""

from __future__ import annotations

import pytest

from labbox.boxscope.context import BoxContext, resolve_box_context
from labbox.boxscope.errors import (
    BOX_ACCESS_DENIED,
    BOX_CONTEXT_REQUIRED,
    CROSS_BOX_REFERENCE,
    INDEX_RECORD_UNSCOPED,
    BoxScopeError,
)
from labbox.boxscope.index import BoxIndex
from labbox.boxscope.material import BoxMaterial, stamp_box
from labbox.boxscope.models import Dataset
from labbox.boxscope.qa import (
    BoxCache,
    BoxMemory,
    build_agent_context,
    check_answer_evidence,
    evidence_gate_error,
)
from labbox.boxscope.registry import BoxRegistry
from labbox.boxscope.retrieval import citations, search
from labbox.parsing import EvidenceSpan, Paper, parse_pasted_text, parse_pdf_bytes
from labbox.parsing.search import search_box
from labbox.parsing.store import PaperStore

OWNER = "researcher-1"
OUTSIDER = "researcher-2"

# One invented token per box. A query for the other box's token has exactly one
# possible answer: no hits at all.
MARKER_A = "only-in-box-alpha-7f3d"
MARKER_B = "only-in-box-beta-9c1e"

NOTE_A = f"{MARKER_A} 生物炭投加量 2 g/L，240 min 去除率 62%。"
NOTE_B = f"{MARKER_B}  Adsorption reached 46.2 mg/g within 120 min at pH 3."


@pytest.fixture()
def material() -> BoxMaterial:
    return BoxMaterial()


@pytest.fixture()
def registry() -> BoxRegistry:
    reg = BoxRegistry()
    reg.create(name="课题 A", owner_user_id=OWNER, box_id="box-A")
    reg.create(name="课题 B", owner_user_id=OWNER, box_id="box-B")
    reg.create(name="他人课题 C", owner_user_id=OUTSIDER, box_id="box-C")
    return reg


@pytest.fixture()
def box_a(registry) -> BoxContext:
    return resolve_box_context("box-A", user_id=OWNER, registry=registry)


@pytest.fixture()
def box_b(registry) -> BoxContext:
    return resolve_box_context("box-B", user_id=OWNER, registry=registry)


@pytest.fixture()
def filled(material, box_a, box_b, synthetic_paper_pdf) -> BoxMaterial:
    """Both boxes hold a paper and a note; only their markers differ."""

    material.add_parsed_paper(
        box_a, parse_pdf_bytes(synthetic_paper_pdf, box_id="box-A", file_name="a.pdf")
    )
    material.add_parsed_paper(box_b, parse_pasted_text(_long_english_body(), box_id="box-B"))
    material.create_note(box_a, content=NOTE_A, title="A 盒记录")
    material.create_note(box_b, content=NOTE_B, title="B 盒记录")
    material.add_dataset(
        box_a, Dataset(name="A 盒动力学", box_id="box-A", file_name="kinetics.csv")
    )
    material.add_dataset(
        box_b, Dataset(name="B 盒动力学", box_id="box-B", file_name="isotherm.csv")
    )
    return material


def _long_english_body() -> str:
    return (
        "Biochar removed hexavalent chromium from plating wastewater.\n\n"
        "Langmuir adsorption reached 46.2 mg/g within 120 min at pH 3, and the "
        "pseudo-second-order model described the kinetics with R2 above 0.999.\n\n"
        "Column tests with 2 g/L biochar kept the effluent below the limit.\n"
    ) * 2


# --- 验收场景 1：各盒唯一标记词，切到 A 查 B 的词什么都没有 --------------------


def test_searching_box_a_for_box_bs_marker_finds_nothing(filled, box_a, box_b):
    assert search(box_a, filled.index, query=MARKER_B) == []
    assert search(box_b, filled.index, query=MARKER_A) == []
    assert search(box_a, filled.index, query=MARKER_A) != []


def test_agent_context_for_a_foreign_topic_says_this_box_has_too_little(filled, box_a):
    pack = build_agent_context(box_a, filled.index, MARKER_B)

    assert pack.has_evidence is False
    assert pack.snippets == []
    assert pack.status == "no_evidence"
    assert pack.box_id == "box-A"


def test_a_citation_request_for_a_foreign_box_is_refused(filled, box_a, box_b):
    foreign = filled.list_spans(box_b)[0].id
    own = filled.list_spans(box_a)[0].id

    with pytest.raises(BoxScopeError) as refused:
        citations(box_a, filled.index, [own, foreign])
    assert refused.value.code == CROSS_BOX_REFERENCE
    assert MARKER_B not in str(refused.value.to_dict())


# --- 验收场景 2：B 盒再相关，也不会被 A 盒召回 --------------------------------


def test_a_query_returns_only_this_boxes_records_even_when_another_box_scores_higher(filled, box_a, box_b):
    topic = "吸附 去除率 动力学 biochar"

    hits_a = search(box_a, filled.index, query=topic, limit=5)
    hits_b = search(box_b, filled.index, query=topic, limit=5)

    assert hits_a and hits_b
    assert {hit.evidence_id for hit in hits_a}.isdisjoint({hit.evidence_id for hit in hits_b})
    assert all(hit.box_id == "box-A" for hit in hits_a)
    # The point of the scenario: B's material ranks higher for this query, and
    # A's result set still cannot see it.
    assert hits_b[0].score > hits_a[0].score or hits_a[0].source_type == "note"


# --- 验收场景 3：提交其他盒子的 ID 拿不到内容或元信息 --------------------------


def test_foreign_object_ids_are_refused_without_saying_they_exist(filled, box_a, box_b):
    foreign_paper = filled.list_papers(box_b)[0]
    foreign_note = filled.list_notes(box_b)[0]
    foreign_dataset = filled.list_datasets(box_b)[0]
    foreign_span = filled.list_spans(box_b)[0]

    for call in (
        lambda: filled.get_paper(box_a, foreign_paper.id),
        lambda: filled.get_note(box_a, foreign_note.id),
        lambda: filled.get_dataset(box_a, foreign_dataset.id),
        lambda: filled.get_span(box_a, foreign_span.id),
    ):
        with pytest.raises(BoxScopeError) as refused:
            call()
        assert refused.value.code == CROSS_BOX_REFERENCE

    with pytest.raises(BoxScopeError) as missing:
        filled.get_note(box_a, "note-that-never-existed")
    # Same code, same message, same details shape: a foreign id and an id that was
    # never issued are indistinguishable, so ids cannot be enumerated.
    with pytest.raises(BoxScopeError) as foreign_error:
        filled.get_note(box_a, foreign_note.id)

    assert missing.value.code == foreign_error.value.code == CROSS_BOX_REFERENCE
    assert missing.value.message == foreign_error.value.message
    assert set(missing.value.details) == set(foreign_error.value.details)


def test_refusal_does_not_leak_the_other_boxes_title_or_text(filled, box_a, box_b):
    foreign_note = filled.list_notes(box_b)[0]

    with pytest.raises(BoxScopeError) as refused:
        filled.get_note(box_a, foreign_note.id)

    payload = str(refused.value.to_dict())
    assert foreign_note.title not in payload
    assert MARKER_B not in payload
    assert "box-B" not in payload


def test_answer_evidence_gate_drops_foreign_ids_and_keeps_in_box_ones(filled, box_a, box_b):
    own, foreign = filled.list_spans(box_a)[0].id, filled.list_spans(box_b)[0].id

    kept, refused_ids = check_answer_evidence(box_a, filled.index, [own, foreign])

    assert [record.id for record in kept] == [own]
    assert refused_ids == [foreign]
    error = evidence_gate_error(box_a, refused_ids)
    assert error is not None and error.code == "ANSWER_EVIDENCE_OUT_OF_BOX"
    assert evidence_gate_error(box_a, []) is None


# --- 验收场景 4：没有盒子上下文 / 盒子不存在 / 无权访问，一律失败关闭 -----------


@pytest.mark.parametrize("unusable", [None, "", "   ", 123, ["box-A"]])
def test_missing_box_context_never_falls_back_to_a_global_search(unusable):
    with pytest.raises(BoxScopeError) as refused:
        resolve_box_context(unusable, user_id=OWNER)
    assert refused.value.code == BOX_CONTEXT_REQUIRED


def test_unknown_box_and_unauthorised_box_answer_identically(registry):
    with pytest.raises(BoxScopeError) as unknown:
        resolve_box_context("box-does-not-exist", user_id=OWNER, registry=registry)
    with pytest.raises(BoxScopeError) as foreign:
        resolve_box_context("box-C", user_id=OWNER, registry=registry)
    with pytest.raises(BoxScopeError) as anonymous:
        resolve_box_context("box-A", user_id=None, registry=registry)

    assert unknown.value.code == foreign.value.code == BOX_ACCESS_DENIED
    assert unknown.value.message == foreign.value.message
    assert anonymous.value.code == BOX_CONTEXT_REQUIRED


def test_an_index_read_without_a_box_is_refused(filled):
    with pytest.raises(BoxScopeError) as refused:
        filled.index.records("")
    assert refused.value.code == BOX_CONTEXT_REQUIRED


def test_a_store_query_without_a_box_returns_nothing(filled, box_a):
    assert filled.store.papers("") == []
    assert filled.store.spans("") == []
    assert filled.store.papers(box_a.box_id) != []


# --- 验收场景 5：缓存与会话记忆按盒子隔离 ------------------------------------


def test_cache_keys_carry_the_box_so_two_boxes_never_share_an_answer(box_a, box_b):
    cache = BoxCache()

    key_a = cache.put(box_a, "box_qa", {"answer": "A 的结论"}, "吸附")
    key_b = cache.put(box_b, "box_qa", {"answer": "B 的结论"}, "吸附")

    assert key_a != key_b
    assert cache.get(box_a, "box_qa", "吸附") == {"answer": "A 的结论"}
    assert cache.get(box_b, "box_qa", "吸附") == {"answer": "B 的结论"}
    assert ":box-A:" in key_a
    assert cache.invalidate_box("box-A") == 1
    assert cache.get(box_a, "box_qa", "吸附") is None
    assert cache.get(box_b, "box_qa", "吸附") is not None


def test_session_memory_does_not_follow_the_user_into_the_next_box(box_a, box_b):
    memory = BoxMemory()
    memory.append(box_a, "session-1", "user", "A 盒的预实验数据？")
    memory.append(box_a, "session-1", "assistant", "62%。")

    assert [turn["content"] for turn in memory.turns(box_b, "session-1")] == []
    assert len(memory.turns(box_a, "session-1")) == 2
    assert memory.forget_box("box-A") == 1
    assert memory.turns(box_a, "session-1") == []


def test_a_cached_answer_from_another_box_is_not_served(box_a, box_b):
    cache = BoxCache()
    key = cache.put(box_a, "box_qa", {"box_id": "box-A", "answer": "A 的结论"}, "吸附")

    assert cache._scopes[key] == "box-A"
    # The key itself is the guard: box B cannot name this entry even by accident.
    assert cache.get(box_b, "box_qa", "吸附") is None


# --- 验收场景 6：每类资料与索引分块都能查出正确的 box_id -----------------------


def test_every_material_and_index_record_in_a_box_reports_its_box_id(filled, box_a):
    report = filled.audit(box_a)

    groups = [report["papers"], report["evidence_spans"], report["notes"], report["datasets"], report["index_records"]]
    assert all(groups), "每一类资料都要能被审计到"
    assert all(row["ok"] for group in groups for row in group)
    assert {row["box_id"] for row in report["index_records"]} == {"box-A"}


def test_index_records_keep_the_source_object_id(filled, box_a):
    records = filled.index.records("box-A")

    assert {(record.source_type, record.source_id) for record in records} >= {
        ("note", filled.list_notes(box_a)[0].id),
        ("dataset", filled.list_datasets(box_a)[0].id),
    }
    paper_records = [record for record in records if record.source_type == "paper"]
    assert paper_records and all(record.paper_id == record.source_id for record in paper_records)


# --- 写入侧：box_id 来自已验证的作用域，不来自请求体 ---------------------------


def test_a_payload_claiming_another_box_is_refused_not_relabelled(box_a):
    paper = Paper(id="paper-1", box_id="box-B", title="别人的论文")

    with pytest.raises(BoxScopeError) as refused:
        stamp_box(box_a, paper, object_type="paper")

    assert refused.value.code == "BOX_ID_CONFLICT"
    assert paper.box_id == "box-B", "拒绝时不得顺手改写来源对象"


def test_an_object_without_a_box_gets_the_verified_scope(box_a):
    note = {"content": "本盒补充的笔记", "title": None}

    assert stamp_box(box_a, note, object_type="note") == "box-A"
    assert note["box_id"] == "box-A"


def test_a_parse_result_whose_span_disagrees_with_its_paper_is_refused(box_a, box_b, material):
    result = parse_pasted_text(_long_english_body(), box_id="box-B")
    result.spans[0].box_id = "box-A"

    with pytest.raises(BoxScopeError) as refused:
        material.add_parsed_paper(box_b, result)
    assert refused.value.code == "BOX_ID_CONFLICT"
    assert material.index.records("box-B") == []


# --- 旧索引：缺 box_id 的记录隔离，不猜归属 ----------------------------------


def test_a_span_from_another_box_blocks_the_whole_parse_write(box_a, material):
    result = parse_pasted_text(_long_english_body(), box_id="box-A")
    result.spans[0].box_id = "box-B"

    with pytest.raises(BoxScopeError) as refused:
        material.add_parsed_paper(box_a, result)

    assert refused.value.code == "BOX_ID_CONFLICT"
    assert material.index.records("box-A") == []


def test_the_paper_store_quarantines_a_foreign_span_instead_of_storing_it(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id="box-A", file_name="a.pdf")
    stray = EvidenceSpan(
        id="stray-span", box_id="box-B", paper_id=result.paper.id, text="另一个盒子的片段"
    )
    result.spans.append(stray)
    store = PaperStore()

    store.add(result)

    assert [item["object_id"] for item in store.quarantined] == ["stray-span"]
    assert store.needs_reindex is True
    assert "stray-span" not in {span.id for span in store.spans("box-A")}
    assert store.span_in_box("stray-span", "box-A") is None
    assert store.span_in_box("stray-span", "box-B") is None
    hits = search_box(store, box_id="box-A", query="另一个盒子的片段")
    assert all(hit.evidence_id != "stray-span" for hit in hits)


def test_legacy_index_records_without_a_box_are_quarantined_on_load(filled, box_a):
    payload = filled.index.export()
    legacy = dict(payload["records"][0])
    legacy["id"] = "legacy-1"
    legacy.pop("box_id")
    payload["records"] = [legacy]

    rebuilt = BoxIndex.load(payload)

    assert rebuilt.needs_reindex is True
    assert [item.reason_code for item in rebuilt.quarantine] == [INDEX_RECORD_UNSCOPED]
    assert rebuilt.boxes() == []


def test_a_paper_without_a_box_id_is_not_loaded_into_some_other_box(synthetic_paper_pdf):
    store = PaperStore()
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id="box-A", file_name="a.pdf")
    store.add(result)
    payload = store.export()
    payload["papers"][0]["box_id"] = ""
    payload["spans"][0]["box_id"] = ""

    rebuilt = PaperStore.load(payload)

    assert rebuilt.papers("box-A") == []
    assert rebuilt.spans("box-A") == []
    assert rebuilt.needs_reindex is True
    assert {item["reason_code"] for item in rebuilt.quarantined} == {
        INDEX_RECORD_UNSCOPED,
        "INDEX_SOURCE_MISSING",
    }


def test_adding_a_paper_without_a_box_is_refused(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id="box-A", file_name="a.pdf")
    result.paper.box_id = ""
    store = PaperStore()

    with pytest.raises(ValueError):
        store.add(result)


def test_a_paper_re_parsed_into_another_box_leaves_the_first_box(synthetic_paper_pdf):
    store = PaperStore()
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id="box-A", file_name="a.pdf")
    store.add(result)

    result.paper.box_id = "box-B"
    for span in result.spans:
        span.box_id = "box-B"
    store.add(result)

    assert store.papers("box-A") == []
    assert store.spans("box-A") == []
    assert [paper.id for paper in store.papers("box-B")] == [result.paper.id]
