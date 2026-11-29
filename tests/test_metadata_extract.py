"""Task 3.3: metadata extraction, review states, evidence links and failures."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_samples  # noqa: E402
from labbox.metadata import (  # noqa: E402
    META_INPUT_UNREADABLE,
    META_NO_METADATA,
    METADATA_FIELDS,
    PaperDocument,
    extract_from_parse_result,
    extract_from_store,
    extract_metadata,
)
from labbox.metadata.models import FIELD_TARGETS  # noqa: E402
from labbox.parsing import (  # noqa: E402
    PDF_NO_TEXT_LAYER,
    PaperStore,
    ProcessingStatus,
    async_response,
    parse_pdf_bytes,
    parse_pasted_text,
)

BOX = "box-44444444-4444-4444-4444-444444444444"
RICH_URL = "https://example.org/watres/121045"


def _pdf(lines_per_page, title_meta=None):
    pages = [[(line, 10.0, False) for line in page] for page in lines_per_page]
    return make_samples.build_pdf(pages, title=title_meta)


def _extract(payload: bytes, **kwargs):
    parsed = parse_pdf_bytes(payload, box_id=BOX, file_name="paper.pdf", **kwargs)
    return parsed, extract_from_parse_result(parsed)


# --------------------------------------------------------------------------
# the happy path


def test_rich_front_matter_completes_every_field(meta_rich_pdf):
    parsed, result = _extract(meta_rich_pdf, source_url=RICH_URL)
    paper = result.paper

    assert result.status is ProcessingStatus.COMPLETED
    assert result.warnings == []
    assert paper.title.startswith("Adsorption of methylene blue")
    assert paper.authors == ["Chih-Yu Lin", "Wei Zhang", "Ana P. Souza"]
    assert paper.year == 2024
    assert paper.keywords == [
        "biochar",
        "methylene blue",
        "Langmuir isotherm",
        "adsorption kinetics",
    ]
    assert paper.doi == "10.1016/j.watres.2024.121045"
    assert paper.source_url == RICH_URL
    # 摘要保留原文用词，且不混入关键词行。
    assert "46.2 mg/g" in paper.abstract
    assert "Keywords:" not in paper.abstract
    assert all(
        paper.metadata_review[name] == "pending" for name in METADATA_FIELDS
    )


def test_machine_extraction_never_marks_a_field_confirmed(meta_rich_pdf):
    _parsed, result = _extract(meta_rich_pdf, source_url=RICH_URL)

    assert set(result.paper.metadata_review.values()) == {"pending"}
    assert "confirmed" not in json.dumps(result.to_report())


def test_extracted_fields_point_at_evidence_of_the_same_paper(meta_rich_pdf):
    _parsed, result = _extract(meta_rich_pdf)
    paper = result.paper
    spans = {span.id: span for span in result.spans}

    for name in METADATA_FIELDS:
        value = getattr(paper, FIELD_TARGETS[name])
        if value in (None, []):
            continue
        ids = paper.metadata_evidence_ids[name]
        if name == "source_url":
            assert ids == []  # 导入时提供的链接，正文里没有对应片段
            continue
        assert ids, f"{name} 有值却没有出处"
        for evidence_id in ids:
            span = spans[evidence_id]
            assert span.paper_id == paper.id and span.box_id == BOX

    year_span = spans[paper.metadata_evidence_ids["year"][0]]
    assert "2024" in year_span.text
    keywords_span = spans[paper.metadata_evidence_ids["keywords"][0]]
    assert "biochar" in keywords_span.text


def test_front_matter_lines_get_their_own_evidence_span(meta_rich_pdf):
    parsed, result = _extract(meta_rich_pdf)

    created = [span for span in result.spans if span.id in set(result.new_span_ids)]
    assert created
    for span in created:
        assert span.paragraph_index is None
        assert span.section is None  # 首页刊头不是正文章节，不编造章节名
        assert span.page_start == 1


# --------------------------------------------------------------------------
# ambiguity and missing fields


def test_ambiguous_publication_year_and_cut_byline_need_review(meta_ambiguous_pdf):
    _parsed, result = _extract(meta_ambiguous_pdf)
    paper = result.paper

    assert result.status is ProcessingStatus.PARTIAL
    assert paper.authors == ["Zhou Ming", "Li Qian"]
    assert paper.metadata_review["authors"] == "needs_review"
    assert paper.metadata_review["year"] == "needs_review"
    assert paper.year in (2019, 2024)
    assert paper.keywords == []
    assert paper.metadata_review["keywords"] == "needs_review"
    assert any("发表年份" in warning for warning in result.warnings)
    assert any("作者" in warning for warning in result.warnings)


def test_submission_and_copyright_years_are_not_used_as_publication_year():
    payload = _pdf(
        [
            [
                "Adsorption of dyes on biochar prepared at several temperatures",
                "Chih-Yu Lin, Wei Zhang",
                "Received: 3 February 2023",
                "Accepted: 19 July 2023",
                "© 2023 by the authors. Licensee Example Press.",
                "Abstract",
                "Batch tests were run at 25 degrees Celsius and 100 rpm for 120 min.",
                "Keywords: biochar; dye removal; kinetics",
                "1. Introduction",
                "Textile effluents remain difficult to treat at low cost in many regions.",
            ]
        ]
    )

    _parsed, result = _extract(payload)

    assert result.paper.year is None
    assert result.paper.metadata_review["year"] == "needs_review"
    assert any("投稿" in warning or "版权" in warning for warning in result.warnings)
    # 其余字段仍能提取，缺失项逐个说明而不是整体失败。
    assert result.paper.authors == ["Chih-Yu Lin", "Wei Zhang"]
    assert result.paper.keywords == ["biochar", "dye removal", "kinetics"]
    assert result.status is ProcessingStatus.PARTIAL


def test_affiliation_and_thanks_are_not_authors():
    payload = _pdf(
        [
            [
                "Biochar properties across pyrolysis temperatures in a rotary kiln",
                "Department of Environmental Engineering, Example University, City 400",
                "Abstract",
                "Surface area increased with temperature while yields decreased.",
                "1. Introduction",
                "Biochar properties depend strongly on the pyrolysis conditions used.",
                "Acknowledgements",
                "The authors thank M. Okafor for laboratory support.",
            ]
        ]
    )

    _parsed, result = _extract(payload)

    assert result.paper.authors == []
    assert result.paper.metadata_review["authors"] == "needs_review"
    assert any("作者" in warning for warning in result.warnings)
    assert all("Okafor" not in author for author in result.paper.authors)


def test_doi_is_not_turned_into_a_guessed_publisher_url(meta_rich_pdf):
    _parsed, result = _extract(meta_rich_pdf)

    assert result.paper.doi == "10.1016/j.watres.2024.121045"
    assert result.paper.source_url is None
    assert result.paper.metadata_review["source_url"] == "needs_review"


def test_imported_doi_wins_and_conflict_is_flagged(meta_rich_pdf):
    _parsed, result = _extract(meta_rich_pdf, doi="10.2000/other.2024.7")

    assert result.paper.doi == "10.2000/other.2024.7"
    assert result.paper.metadata_review["doi"] == "needs_review"
    assert any("不一致" in warning for warning in result.warnings)


def test_imported_doi_matching_the_paper_keeps_its_evidence(meta_rich_pdf):
    _parsed, result = _extract(meta_rich_pdf, doi="https://doi.org/10.1016/j.watres.2024.121045")
    paper = result.paper

    assert paper.doi == "10.1016/j.watres.2024.121045"
    assert paper.metadata_review["doi"] == "pending"
    assert paper.metadata_evidence_ids["doi"]


def test_reference_list_doi_is_not_taken_as_the_paper_doi():
    payload = _pdf(
        [
            [
                "Kinetics of methylene blue removal by unmodified rice husk biochar",
                "Ana P. Souza and Wei Zhang",
                "Abstract",
                "The Langmuir capacity reached 46.2 mg/g at pH 3 in batch tests.",
                "1. Introduction",
                "Dye removal by low-cost adsorbents is widely reviewed each year.",
                "References",
                "[1] Smith J. Biochar review. J Environ Mater. 2020;12:1-9. "
                "https://doi.org/10.1000/jem.2020.12",
            ]
        ]
    )

    _parsed, result = _extract(payload)

    assert result.paper.doi == "10.1000/jem.2020.12"
    assert result.paper.metadata_review["doi"] == "needs_review"
    assert any("参考文献" in warning for warning in result.warnings)


# --------------------------------------------------------------------------
# failures


def test_unreadable_input_propagates_the_parse_error(scanned_pdf):
    parsed = parse_pdf_bytes(scanned_pdf, box_id=BOX, file_name="scan.pdf")
    result = extract_from_parse_result(parsed)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == PDF_NO_TEXT_LAYER
    response = async_response(result, request_id="req-meta")
    assert response["processing_status"] == "failed"
    assert response["data"] is None


def test_paper_without_any_metadata_fails_instead_of_returning_blanks():
    payload = _pdf(
        [
            [
                "The batch reactor was stirred at 100 rpm for four hours and samples were "
                "drawn every thirty minutes for analysis.",
                "Sampling continued until the concentration stopped changing in the supernatant.",
            ]
        ]
    )
    parsed, result = _extract(payload)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == META_NO_METADATA
    assert result.paper.title is None
    assert result.paper.metadata_review == {}
    assert async_response(result)["data"] is None


def test_nothing_to_index_is_an_unreadable_input(meta_rich_pdf):
    parsed = parse_pdf_bytes(meta_rich_pdf, box_id=BOX, file_name="rich.pdf")
    document = PaperDocument(paper=parsed.paper, spans=[], pages=[])

    result = extract_metadata(document)

    assert result.status is ProcessingStatus.FAILED
    assert result.paper is None
    assert result.error.code == META_INPUT_UNREADABLE


def _extract_unknown(document):
    from labbox.metadata.extractor import _RULES  # internal guard only for the error test

    return extract_metadata(document) and _RULES.pop("not-a-field")


# --------------------------------------------------------------------------
# re-extraction and compatibility


def test_a_task_3_2_index_re_extracts_from_spans_and_says_what_it_costs(synthetic_paper_pdf):
    parsed = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")
    store = PaperStore()
    store.add(parsed)
    legacy_index = json.loads(json.dumps(store.export()))
    legacy_index.pop("pages")  # 任务 3.2 的索引没有分页行

    result = extract_from_store(PaperStore.load(legacy_index), parsed.paper.id)

    assert result.status is ProcessingStatus.PARTIAL
    assert any("正文片段" in warning for warning in result.warnings)
    assert result.paper.title == parsed.paper.title
    assert result.paper.year is None
    assert result.paper.metadata_review["year"] == "needs_review"
    # 关键词写在摘要段落末尾，正文片段里仍能读到，但要人工核对。
    assert result.paper.keywords == [
        "biochar",
        "methylene blue",
        "adsorption kinetics",
        "pseudo-second-order",
    ]
    assert result.paper.metadata_review["keywords"] == "needs_review"


def test_re_extraction_from_a_current_index_reuses_the_stored_page_lines(
    synthetic_paper_pdf,
):
    parsed = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")
    store = PaperStore()
    store.add(parsed)
    reloaded = PaperStore.load(json.loads(json.dumps(store.export())))

    result = extract_from_store(reloaded, parsed.paper.id)

    assert not any("正文片段" in warning for warning in result.warnings)
    assert result.paper.authors == ["Chih-Yu Lin", "Wei Zhang"]
    assert result.paper.year == 2024


def test_new_evidence_written_back_into_the_index(meta_rich_pdf):
    parsed = parse_pdf_bytes(meta_rich_pdf, box_id=BOX, file_name="rich.pdf")
    store = PaperStore()
    store.add(parsed)
    before = len(store.spans(BOX))

    result = extract_from_store(store, parsed.paper.id)

    assert result.new_span_ids
    assert len(store.spans(BOX)) == before + len(result.new_span_ids)
    for span_id in result.paper.metadata_evidence_ids["year"]:
        assert store.span_in_box(span_id, BOX) is not None


def test_metadata_survives_the_index_round_trip(synthetic_paper_pdf):
    parsed, result = _extract(synthetic_paper_pdf)
    store = PaperStore()
    store.add(parsed)
    fresh = set(result.new_span_ids)
    store.append_spans(parsed.paper.id, [span for span in result.spans if span.id in fresh])

    reloaded = PaperStore.load(json.loads(json.dumps(store.export())))
    paper = reloaded.require(parsed.paper.id).paper

    assert paper.authors == result.paper.authors
    assert paper.keywords == result.paper.keywords
    assert paper.metadata_review == result.paper.metadata_review
    assert paper.metadata_evidence_ids == result.paper.metadata_evidence_ids


def test_a_paper_saved_before_the_new_fields_still_loads():
    legacy = {
        "schema_version": "1.0",
        "papers": [
            {
                "id": "paper-old",
                "schema_version": "1.0",
                "box_id": BOX,
                "title": "An older imported paper",
                "authors": [],
                "year": None,
                "abstract": None,
                "language": "en",
                "source_type": "pdf_upload",
                "source_url": None,
                "doi": None,
                "file_name": "old.pdf",
                "file_size_bytes": 10,
                "file_ref": "old.pdf",
                "processing_status": "completed",
                "warnings": [],
                "created_at": "2026-11-20T08:30:00Z",
                "updated_at": "2026-11-20T08:30:00Z",
            }
        ],
        "spans": [],
    }

    store = PaperStore.load(legacy)
    paper = store.require("paper-old").paper

    assert paper.keywords == []
    assert paper.metadata_review == {}
    assert paper.metadata_evidence_ids == {}


def test_pasted_text_without_authors_leaves_the_field_empty():
    parsed = parse_pasted_text(
        "Biochar for hexavalent chromium removal: effect of pyrolysis temperature\n\n"
        "Abstract\nHexavalent chromium in groundwater is a health hazard and biochar is a "
        "candidate amendment with a Langmuir capacity of 46.2 mg/g at pH 3.\n\n"
        "1. Introduction\nChromium contamination originates from plating wastewater.\n",
        box_id=BOX,
    )
    result = extract_from_parse_result(parsed)

    assert result.paper.authors == []
    assert result.paper.metadata_review["authors"] == "needs_review"
    assert result.status is ProcessingStatus.PARTIAL
    assert isinstance(result.error, type(None))
