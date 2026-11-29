"""Task 3.3: the review step that turns `pending` into `confirmed`."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from labbox.metadata import (  # noqa: E402
    META_REVIEW_INVALID,
    METADATA_FIELDS,
    MetadataError,
    apply_review,
    confirm_fields,
    extract_from_parse_result,
    unresolved_fields,
)
from labbox.parsing import ProcessingStatus, parse_pdf_bytes  # noqa: E402

BOX = "box-55555555-5555-5555-5555-555555555555"


RICH_URL = "https://example.org/watres/121045"


def _paper(meta_rich_pdf):
    parsed = parse_pdf_bytes(meta_rich_pdf, box_id=BOX, file_name="rich.pdf")
    return extract_from_parse_result(parsed, source_url=RICH_URL).paper


def test_only_the_review_step_can_confirm(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)

    assert all(paper.metadata_review[name] == "pending" for name in METADATA_FIELDS)

    states = confirm_fields(paper, ["title", "abstract"])

    assert states == {"title": "confirmed", "abstract": "confirmed"}
    assert paper.metadata_review["title"] == "confirmed"
    assert paper.metadata_review["year"] == "pending"
    assert paper.updated_at != ""


def test_unresolved_fields_lists_what_the_ui_still_shows(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)
    confirm_fields(paper, ["title"])

    assert unresolved_fields(paper) == [
        name for name in METADATA_FIELDS if name != "title"
    ]


def test_confirming_an_empty_field_is_refused(meta_ambiguous_pdf):
    parsed = parse_pdf_bytes(meta_ambiguous_pdf, box_id=BOX, file_name="ambiguous.pdf")
    paper = extract_from_parse_result(parsed).paper
    before = dict(paper.metadata_review)

    with pytest.raises(MetadataError) as excinfo:
        confirm_fields(paper, ["title", "doi"])

    assert excinfo.value.error_info.code == META_REVIEW_INVALID
    assert "补录" in excinfo.value.error_info.message
    # 拒绝要整批回滚，不能留下半确认状态。
    assert paper.metadata_review == before


def test_a_corrected_value_replaces_the_machine_guess(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)

    apply_review(
        paper,
        {"year": "confirmed", "doi": "confirmed"},
        values={"year": "2024", "doi": "10.1016/j.watres.2024.999999"},
    )

    assert paper.year == 2024 and isinstance(paper.year, int)
    assert paper.doi == "10.1016/j.watres.2024.999999"
    assert paper.metadata_review["doi"] == "confirmed"


def test_authors_and_keywords_have_to_be_lists(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)

    with pytest.raises(MetadataError) as excinfo:
        apply_review(paper, {"authors": "confirmed"}, values={"authors": "Chih-Yu Lin"})

    assert excinfo.value.error_info.code == META_REVIEW_INVALID
    assert "列表" in excinfo.value.error_info.message


@pytest.mark.parametrize("value", ["", "unknown", 45, None, 12024])
def test_a_year_has_to_look_like_a_year(meta_rich_pdf, value):
    paper = _paper(meta_rich_pdf)

    with pytest.raises(MetadataError):
        apply_review(paper, {"year": "confirmed"}, values={"year": value})


def test_only_known_fields_and_states_are_accepted(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)

    with pytest.raises(MetadataError):
        apply_review(paper, {"journal": "confirmed"})
    with pytest.raises(MetadataError):
        apply_review(paper, {"title": "approved"})


def test_review_can_move_a_field_to_another_evidence_span(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)
    other = paper.metadata_evidence_ids["abstract"][0]

    apply_review(
        paper,
        {"title": "confirmed"},
        evidence_ids={"title": [other, "  "]},
    )

    assert paper.metadata_evidence_ids["title"] == [other]


def test_back_to_needs_review_when_the_user_is_not_sure(meta_rich_pdf):
    paper = _paper(meta_rich_pdf)
    confirm_fields(paper, ["title"])

    apply_review(paper, {"title": "needs_review"})

    assert paper.metadata_review["title"] == "needs_review"
    assert "title" in unresolved_fields(paper)


def test_re_extraction_keeps_a_confirmation_it_agrees_with(meta_rich_pdf):
    parsed = parse_pdf_bytes(meta_rich_pdf, box_id=BOX, file_name="rich.pdf")
    first = extract_from_parse_result(parsed).paper
    confirm_fields(first, ["year"])

    again = extract_from_parse_result(parsed)

    assert again.status is ProcessingStatus.PARTIAL
    assert again.paper.metadata_review["year"] == "confirmed"
    assert not any("发表年份" in warning for warning in again.warnings)


def test_re_extraction_cannot_re_confirm_a_changed_value(meta_rich_pdf):
    parsed = parse_pdf_bytes(meta_rich_pdf, box_id=BOX, file_name="rich.pdf")
    paper = extract_from_parse_result(parsed).paper
    confirm_fields(paper, ["year"])
    paper.year = 1999  # 用户改过、重新提取又读回 2024

    result = extract_from_parse_result(parsed)

    assert result.paper.metadata_review["year"] == "needs_review"
    assert any("人工确认" in warning for warning in result.warnings)
