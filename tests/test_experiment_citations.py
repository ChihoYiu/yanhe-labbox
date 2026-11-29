"""任务 3.7 验收：字段级出处、点击定位、无出处不造假、盒子隔离。

全部使用 `tests/conftest.py` 的合成样例，不含真实论文。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from labbox.experiments.card import MISSING_VALUE, build_card
from labbox.experiments.cli import load_document, main, save_document
from labbox.experiments.extract import extract_experiment
from labbox.experiments.provenance import (
    RECORD_KEY,
    REASON_OTHER_BOX,
    STATUS_NO_EVIDENCE,
    STATUS_UNRESOLVED,
    Locator,
    ids_of_field,
    reader_panel_url,
    reader_url,
    resolve_field,
)
from labbox.experiments.reader import build_reader, merge_notes
from labbox.experiments.store import ExperimentStore, ExperimentStoreError
from labbox.extraction.models import ExperimentInfo, StructuredValue, limitation_key
from labbox.parsing.models import ReviewStatus
from labbox.parsing.parser import parse_pdf_bytes, parse_pdf_file, parse_pasted_text
from labbox.parsing.store import PaperStore

BOX = "box-37"


@pytest.fixture()
def parsed_pdf(synthetic_paper_pdf) -> PaperStore:
    store = PaperStore()
    store.add(parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX))
    return store


@pytest.fixture()
def pdf_experiment(parsed_pdf) -> tuple[PaperStore, ExperimentInfo]:
    paper = parsed_pdf.papers(BOX)[0]
    experiment = extract_experiment(
        box_id=BOX, paper_id=paper.id, spans=parsed_pdf.spans(BOX)
    )
    return parsed_pdf, experiment


@pytest.fixture()
def zh_experiment() -> tuple[PaperStore, ExperimentInfo]:
    """Pasted Chinese text: the spans have paragraph indexes but no page numbers."""

    store = PaperStore()
    result = parse_pasted_text(
        Path("samples/synthetic_pasted_zh.txt").read_text(encoding="utf-8"), box_id=BOX
    )
    store.add(result)
    experiment = extract_experiment(
        box_id=BOX, paper_id=result.paper.id, spans=store.spans(BOX)
    )
    return store, experiment


# ------------------------------------------------------------------- 字段出处


def test_every_extracted_value_is_a_substring_of_its_cited_span(pdf_experiment):
    papers, experiment = pdf_experiment
    for entry in experiment.entries():
        assert entry.evidence_ids, f"{entry.name} 没有引用任何片段"
        for evidence_id in entry.evidence_ids:
            span = papers.span_in_box(evidence_id, BOX)
            assert span is not None
            assert entry.raw_value in span.text


def test_each_field_resolves_the_span_it_was_read_from(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    rows = {item.field_key: item for item in card.values if item.field_key}

    dose = rows[f"conditions[{_index_of(experiment, 'conditions', 'adsorbent_dose')}]"]
    assert dose.display == "0.5 g"
    assert "Adsorbent dose was 0.5 g" in dose.evidence.refs[0].text

    speed = rows[f"conditions[{_index_of(experiment, 'conditions', 'agitation_speed')}]"]
    assert speed.display == "100 rpm"
    assert speed.evidence.refs[0].text == dose.evidence.refs[0].text
    # 两句不同的话不能互相顶替：温度来自讨论段，投加量来自方法段
    capacity = rows[f"results[{_index_of(experiment, 'results', 'max_capacity')}]"]
    assert capacity.evidence.refs[0].evidence_id != dose.evidence.refs[0].evidence_id
    assert "1.200 mg/g" in capacity.evidence.refs[0].text


def _index_of(experiment: ExperimentInfo, category: str, name: str) -> int:
    return next(
        index
        for index, item in enumerate(getattr(experiment, category))
        if item.name == name
    )


def test_field_resolution_never_borrows_the_record_list(pdf_experiment):
    papers, experiment = pdf_experiment
    experiment.evidence_ids = ["not-a-real-span"]
    single = resolve_field(papers, experiment, "materials[0]")
    assert "not-a-real-span" not in [ref.evidence_id for ref in single.refs]
    record = resolve_field(papers, experiment, RECORD_KEY)
    assert any(item["evidence_id"] == "not-a-real-span" for item in record.unavailable)


def test_limitations_and_research_object_use_the_field_level_map(pdf_experiment):
    papers, experiment = pdf_experiment
    assert experiment.research_object
    ids = ids_of_field(experiment, "research_object")
    assert ids == experiment.field_evidence["research_object"]
    assert ids_of_field(experiment, "limitations[0]") == []

    experiment.limitations.append("该结论仅在实验室条件下成立。")
    experiment.set_field_evidence(limitation_key(0), [experiment.field_evidence["research_object"][0]])
    row = build_card(papers, experiment).sections[-1].values[0]
    assert row.field_key == limitation_key(0)
    assert row.evidence.refs[0].evidence_id == ids[0]


def test_out_of_range_field_key_resolves_to_nothing(pdf_experiment):
    papers, experiment = pdf_experiment
    assert ids_of_field(experiment, "conditions[99]") == []
    assert ids_of_field(experiment, "nonsense") == []
    assert resolve_field(papers, experiment, "conditions[99]").status == STATUS_NO_EVIDENCE


# --------------------------------------------------------------------- 卡片


def test_card_shows_units_and_never_invents_a_value(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)

    temperature = next(item for item in card.values if item.name == "temperature")
    assert temperature.value_display == "25 degrees Celsius"
    assert temperature.raw_value == "25 degrees Celsius"
    assert temperature.display != "0"

    limitations = [item for item in card.values if item.section_key == "limitations"]
    assert limitations[0].display == MISSING_VALUE
    assert limitations[0].field_key is None
    assert limitations[0].evidence is None
    assert limitations[0].review_text == ""


def test_range_keeps_normalized_value_empty(pdf_experiment):
    _papers, experiment = pdf_experiment
    initial = next(item for item in experiment.conditions if item.name == "initial_concentration")
    assert initial.raw_value.startswith("5 to 100")
    assert initial.normalized_value is None
    variable = next(item for item in experiment.variables if item.name == "initial_concentration")
    assert variable.role == "independent"
    assert variable.review_status == ReviewStatus.NEEDS_REVIEW.value


def test_card_rows_carry_their_own_evidence_state(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    citable = [item for item in card.values if item.evidence and item.evidence.is_citable]
    assert len(citable) >= 10
    for item in citable:
        assert item.evidence.state_label.endswith("条依据")
    for item in card.values:
        if item.evidence and not item.evidence.is_citable:
            assert item.evidence.state_label in {"暂无出处", "出处不可用"}


def test_unreported_headline_conditions_are_named_not_invented(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    names = {item.name for item in experiment.conditions}
    assert "ph" not in names and "sample_size" not in names
    assert [item for item in card.values if item.name in ("ph", "sample_size")] == []
    warning = next(text for text in card.warnings if "论文未报告这些常规条件" in text)
    assert "pH" in warning and "样本量" in warning


def test_card_exposes_the_paper_title_and_review_status(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    assert "Rice Husk Biochar" in card.paper_title
    assert card.title == "Batch experiments"
    assert card.to_dict()["review_status"] == experiment.review_status
    assert card.review_label() == "待核对"


# --------------------------------------------------------------- 点击定位行为


def test_citation_link_jumps_to_the_span_in_that_papers_reader(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    row = next(item for item in card.values if item.name == "pyrolysis_temperature")
    ref = row.evidence.refs[0]
    assert ref.url == reader_url(ref.paper_id, ref.evidence_id)
    assert ref.panel_url == reader_panel_url(ref.paper_id, ref.evidence_id)
    assert ref.url.endswith(f"#{ref.anchor}")
    assert ref.locator.page_start == ref.locator.page_end == 2
    assert ref.locator.has_page
    assert "第 2 页" in ref.locator.label
    assert ref.paper_title and "Rice Husk" in ref.paper_title


def test_page_less_span_locates_by_paragraph_and_says_so(zh_experiment):
    papers, experiment = zh_experiment
    card = build_card(papers, experiment)
    row = next(item for item in card.values if item.name == "pyrolysis_temperature")
    ref = row.evidence.refs[0]
    assert ref.locator.has_page is False
    assert ref.locator.position_kind == "paragraph"
    assert "页" not in ref.locator.label
    assert ref.locator.label.startswith("Methods · 段落")


def test_locator_falls_back_to_section_then_unknown():
    assert Locator(section="Results").label == "无页码与段落序号，按章节定位"
    assert Locator().label == "位置未知"
    assert Locator(page_start=3, page_end=4).label == "第 3-4 页"
    assert Locator(page_start=3).position_kind == "page"


def test_reader_view_labels_which_card_field_each_fragment_supports(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    paper_id = experiment.paper_id
    reader = build_reader(papers, box_id=BOX, paper_id=paper_id, notes=card.notes())
    assert reader.has_page_numbers
    cited = reader.cited_blocks()
    assert cited, "阅读视图没有被卡片引用的片段"

    temperature_span = resolve_field(papers, experiment, "conditions[0]").refs[0].evidence_id
    block = next(item for item in reader.blocks if item.evidence_id == temperature_span)
    assert block.is_cited
    labels = {note.field_key for note in block.notes}
    assert "conditions[0]" in labels
    # 同一句既给 热解温度 又给 热解 方法：两处都该出现，且不会互相借用
    assert "methods[0]" in labels

    payload = reader.to_dict()
    panel = next(item for item in payload["panels"] if item["evidence_id"] == temperature_span)
    assert panel["text"] == block.text
    assert panel["locator"]["has_page"] is True


def test_merge_notes_keeps_fields_from_several_cards(pdf_experiment):
    papers, experiment = pdf_experiment
    card = build_card(papers, experiment)
    merged = merge_notes([card.notes()])
    assert merged == card.notes()
    span_id = resolve_field(papers, experiment, "conditions[0]").refs[0].evidence_id
    assert len(merged[span_id]) == len(set(merged[span_id]))


# ----------------------------------------------------------------- 盒子隔离


def test_card_store_refuses_a_paper_from_another_box(zh_experiment):
    papers, experiment = zh_experiment
    cards = ExperimentStore(papers=papers)
    cards.add(experiment)
    other = ExperimentInfo(id="x", box_id="box-other", paper_id=experiment.paper_id)
    with pytest.raises(ExperimentStoreError):
        cards.add(other)
    assert cards.get(experiment.id, "box-other") is None
    assert cards.list("box-other") == []


def test_cross_box_evidence_yields_no_text_only_a_reason(pdf_experiment):
    papers, experiment = pdf_experiment
    other_box = "box-37-neighbor"
    papers.add(
        parse_pdf_bytes(Path("samples/synthetic_meta_rich.pdf").read_bytes(), box_id=other_box)
    )
    foreign = papers.spans(other_box)[0]

    experiment.materials[0].evidence_ids = [foreign.id]
    evidence = resolve_field(papers, experiment, "materials[0]")
    assert evidence.status == STATUS_UNRESOLVED
    assert evidence.refs == []
    assert not evidence.is_citable
    assert evidence.unavailable[0]["reason"] == REASON_OTHER_BOX
    assert foreign.text not in json.dumps(evidence.to_dict(), ensure_ascii=False)


def test_an_unknown_span_id_is_reported_as_missing(pdf_experiment):
    papers, experiment = pdf_experiment
    experiment.materials[0].evidence_ids = ["deleted-span"]
    evidence = resolve_field(papers, experiment, "materials[0]")
    assert evidence.status == STATUS_UNRESOLVED
    assert evidence.note == "引用的证据片段已不在当前盒子中"


def test_span_lookup_is_scoped_by_box(pdf_experiment):
    papers, experiment = pdf_experiment
    span_id = experiment.evidence_ids[0]
    assert papers.span_in_box(span_id, BOX) is not None
    assert papers.span_in_box(span_id, "box-other") is None


# ------------------------------------------------------------------ CLI / JSON


def test_document_round_trip_keeps_field_citations(pdf_experiment, tmp_path: Path):
    papers, experiment = pdf_experiment
    document = tmp_path / "card.json"
    document.write_text(
        json.dumps(save_document(papers, [experiment], [BOX]), ensure_ascii=False),
        encoding="utf-8",
    )
    reloaded_papers, reloaded_cards = load_document(str(document))
    again = reloaded_cards.require(experiment.id, BOX)
    assert again.field_evidence == experiment.field_evidence
    assert [item.raw_value for item in again.entries()] == [
        item.raw_value for item in experiment.entries()
    ]
    card = build_card(reloaded_papers, again)
    row = next(item for item in card.values if item.name == "temperature")
    assert row.evidence.is_citable


def test_cli_cite_command_reports_the_located_fragment(tmp_path, capsys):
    document = str(tmp_path / "cli.json")
    assert main(
        [
            "extract",
            "--pdf",
            "samples/synthetic_paper.pdf",
            "--box-id",
            "box-cli",
            "--out",
            document,
        ]
    ) == 0
    captured = capsys.readouterr()
    experiment_id = [
        line for line in captured.out.splitlines() if "experiment_id=" in line
    ][0].split("=", 1)[1].strip()

    assert main(
        [
            "cite",
            "--index",
            document,
            "--box-id",
            "box-cli",
            "--experiment-id",
            experiment_id,
            "--field",
            "conditions[0]",
        ]
    ) == 0
    out = capsys.readouterr().out
    assert "800 degrees Celsius" in out
    assert "第 2 页" in out
    assert "reader-" in out

    assert main(
        [
            "cite",
            "--index",
            document,
            "--box-id",
            "box-cli",
            "--experiment-id",
            experiment_id,
            "--field",
            "limitations[0]",
        ]
    ) == 2


def test_cli_emits_the_card_view_model(tmp_path, capsys):
    document = str(tmp_path / "cli.json")
    payload_path = str(tmp_path / "card.json")
    main(["extract", "--pdf", "samples/synthetic_paper.pdf", "--box-id", "box-json",
          "--out", document])
    capsys.readouterr()
    assert main(["card", "--index", document, "--box-id", "box-json",
                 "--json", payload_path]) == 0
    payload = json.loads(Path(payload_path).read_text(encoding="utf-8"))
    sections = {item["key"]: item for item in payload["sections"]}
    assert sections["conditions"]["values"][0]["evidence"]["is_citable"]
    assert sections["limitations"]["values"][0]["value"] == MISSING_VALUE
    assert sections["limitations"]["values"][0]["evidence"] is None
    link = sections["conditions"]["values"][0]["evidence"]["refs"][0]
    assert link["url"].startswith("reader-") and "#" in link["url"]
    assert link["locator"]["has_page"] is True


def test_structured_value_default_evidence_list_is_not_shared():
    first = StructuredValue(name="a")
    second = StructuredValue(name="b")
    first.evidence_ids.append("id-1")
    assert second.evidence_ids == []


def test_extraction_refuses_spans_of_another_paper():
    store = PaperStore()
    a = parse_pdf_file(Path("samples/synthetic_paper.pdf"), box_id=BOX)
    b = parse_pdf_file(Path("samples/synthetic_meta_rich.pdf"), box_id=BOX)
    store.add(a)
    store.add(b)
    experiment = extract_experiment(box_id=BOX, paper_id=a.paper.id, spans=store.spans(BOX))
    for entry in experiment.entries():
        for evidence_id in entry.evidence_ids:
            assert store.span_in_box(evidence_id, BOX).paper_id == a.paper.id
