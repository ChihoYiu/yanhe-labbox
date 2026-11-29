"""Retrieval: keyword hits must walk back to the paper and its position."""

from __future__ import annotations

from labbox.parsing import PaperStore, parse_pasted_text, parse_pdf_bytes, search_box

BOX = "box-44444444-4444-4444-4444-444444444444"
OTHER_BOX = "box-55555555-5555-5555-5555-555555555555"

CHINESE_PASTE = """生物炭对亚甲基蓝的吸附动力学与孔结构影响

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度与投加量对亚甲基蓝去除率的影响。

3. 结果
投加量为 5 g/L、转速 100 rpm、温度 25 摄氏度时，平衡吸附量达到 1.200 mg/g。
"""


def _store_with_pdf(synthetic_paper_pdf) -> PaperStore:
    store = PaperStore()
    store.add(parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf"))
    return store


def test_keyword_hit_returns_paper_and_page(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)
    paper = store.papers(BOX)[0]

    hits = search_box(store, box_id=BOX, query="pseudo-second-order")

    assert hits, "the parsed fragments must be retrievable"
    top = hits[0]
    assert top.paper_id == paper.id
    assert top.page_start in {1, 2, 3}
    assert top.locator.startswith("第 ")
    assert "pseudo-second-order" in top.text.lower()
    assert top.snippet.lower().count("pseudo-second-order") >= 1
    # The hit carries the evidence id the QA layer cites.
    assert top.to_dict()["evidence_id"] == top.evidence_id


def test_specific_page_is_reachable_from_its_own_phrase(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)

    hits = search_box(store, box_id=BOX, query="pyrolysed at 800 degrees")

    assert hits
    assert hits[0].page_start == 2
    assert hits[0].section == "Methods"


def test_query_scoped_to_one_box(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)
    store.add(parse_pasted_text(CHINESE_PASTE, box_id=OTHER_BOX))

    assert search_box(store, box_id=BOX, query="亚甲基蓝") == []
    hits = search_box(store, box_id=OTHER_BOX, query="亚甲基蓝")
    assert hits and hits[0].box_id == OTHER_BOX and hits[0].page_start is None
    assert hits[0].paragraph_index is not None


def test_chinese_query_and_bigrams_match(synthetic_paper_pdf):
    store = PaperStore()
    result = parse_pasted_text(CHINESE_PASTE, box_id=BOX)
    store.add(result)

    hits = search_box(store, box_id=BOX, query="平衡吸附量")

    assert hits
    assert "1.200 mg/g" in hits[0].text
    assert hits[0].locator.startswith("段落 ")


def test_multi_word_phrase_outranks_scattered_terms(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)

    hits = search_box(store, box_id=BOX, query="methylene blue adsorption")

    assert hits
    assert "methylene blue" in hits[0].text.lower()


def test_unknown_term_returns_nothing(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)

    assert search_box(store, box_id=BOX, query="zeolite municipal sludge") == []
    assert search_box(store, box_id=BOX, query="") == []


def test_store_round_trips_through_one_json_document(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)
    restored = PaperStore.load(store.export())

    assert len(restored) == len(store)
    assert search_box(restored, box_id=BOX, query="pseudo-second-order")
    payload_json = str(store.export())
    assert "\\" not in payload_json.replace("\\n", "")


def test_limit_is_respected(synthetic_paper_pdf):
    store = _store_with_pdf(synthetic_paper_pdf)

    assert len(search_box(store, box_id=BOX, query="biochar", limit=2)) <= 2
