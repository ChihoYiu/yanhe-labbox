"""PDF parsing: status, recognised fields and failure classification."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_samples  # noqa: E402
from labbox.parsing import (  # noqa: E402
    EMPTY_INPUT,
    PDF_CORRUPTED,
    PDF_ENCRYPTED,
    PDF_NO_TEXT_LAYER,
    SCANNED_PDF_MESSAGE,
    UNSUPPORTED_FORMAT,
    ProcessingStatus,
    parse_pdf_bytes,
)

BOX = "box-11111111-1111-1111-1111-111111111111"


def _pdf(lines_per_page, title_meta=None):
    pages = [[(line, 10.0, False) for line in page] for page in lines_per_page]
    return make_samples.build_pdf(pages, title=title_meta)


def test_full_text_pdf_produces_paged_spans(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")

    assert result.status is ProcessingStatus.COMPLETED
    assert result.error is None
    assert result.warnings == []
    assert result.paper.processing_status == "completed"
    assert result.paper.source_type == "pdf_upload"
    assert result.paper.file_size_bytes == len(synthetic_paper_pdf)
    assert result.spans, "a text-layer PDF must produce searchable spans"
    assert {span.page_start for span in result.spans} >= {1, 2, 3}
    assert all(span.page_start is None or span.page_start >= 1 for span in result.spans)
    assert all(span.paragraph_index is not None and span.paragraph_index >= 0 for span in result.spans)
    assert all(span.box_id == BOX and span.paper_id == result.paper.id for span in result.spans)


def test_title_and_abstract_are_read_not_invented(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")

    assert result.paper.title == (
        "Methylene Blue Adsorption by Rice Husk Biochar: Kinetics and Pore Properties"
    )
    assert result.paper.abstract is not None
    assert "pseudo-second-order" in result.paper.abstract
    # Original wording is preserved verbatim, not rewritten.
    assert "1.200 mg/g" in result.paper.abstract


def test_section_labels_come_from_known_headings_only(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")
    sections = {span.section for span in result.spans}

    assert "Methods" in sections
    assert "Results" in sections
    assert "Conclusions" in sections
    # Numbered sub-headings are not promoted to invented section names.
    assert not any(section and section.startswith("2.") for section in sections)


def test_reference_list_is_not_indexed_as_body(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")

    assert all("Smith J." not in span.text for span in result.spans)
    assert all("References" != span.section for span in result.spans)


def test_flat_layout_reports_partial_and_names_what_is_missing(tmp_path):
    payload = _pdf(
        [
            [
                "A batch study of adsorption on biochar surfaces and pore structure.",
                "Abstract",
                "We measured methylene blue uptake at several initial concentrations.",
                "1. Introduction",
                "Dyes in textile effluent remain difficult to remove cheaply.",
            ]
        ]
    )

    result = parse_pdf_bytes(payload, box_id=BOX, file_name="flat.pdf")

    # Every line shares one font size, so there is no typographic title signal:
    # the title stays null and the run is reported as partial, never as a guess.
    assert result.status is ProcessingStatus.PARTIAL
    assert result.paper.title is None
    assert result.paper.abstract is not None
    assert any("标题" in warning for warning in result.warnings)
    assert result.spans


def test_metadata_title_is_preferred_but_not_when_it_is_the_file_name():
    payload = _pdf([["Body text about methylene blue adsorption kinetics and isotherms here."]] * 2,
                   title_meta="report-2024")

    result = parse_pdf_bytes(payload, box_id=BOX, file_name="report-2024.pdf")

    assert result.paper.title is None
    assert result.status is ProcessingStatus.PARTIAL


def test_single_page_without_text_layer_fails_as_scanned(scanned_pdf):
    result = parse_pdf_bytes(scanned_pdf, box_id=BOX, file_name="scan.pdf")

    assert result.status is ProcessingStatus.FAILED
    assert result.paper is None
    assert result.spans == []
    assert result.error is not None
    assert result.error.code == PDF_NO_TEXT_LAYER
    assert result.error.message == SCANNED_PDF_MESSAGE
    assert result.error.retryable is False
    assert result.error.details["likely_scanned"] is True
    assert result.error.details["ocr_supported"] is False


@pytest.mark.parametrize(
    "payload,file_name,expected_code",
    [
        (b"", "empty.pdf", EMPTY_INPUT),
        (b"%PDF-1.7\nthis is not a real body\n", "broken.pdf", PDF_CORRUPTED),
        ("docx", "notes.docx", UNSUPPORTED_FORMAT),
    ],
)
def test_bad_uploads_get_stable_codes(payload, file_name, expected_code, not_a_pdf):
    if payload == "docx":
        payload = not_a_pdf
    result = parse_pdf_bytes(payload, box_id=BOX, file_name=file_name)

    assert result.status is ProcessingStatus.FAILED
    assert result.paper is None and result.spans == [] and result.warnings == []
    assert result.error.code == expected_code
    assert result.error.message


def test_encrypted_pdf_is_not_reported_as_success(encrypted_pdf):
    result = parse_pdf_bytes(encrypted_pdf, box_id=BOX, file_name="locked.pdf")

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == PDF_ENCRYPTED
    assert result.paper is None


@pytest.mark.parametrize(
    "payload,file_name",
    [
        (b"", "empty.pdf"),
        (b"%PDF-1.7\njunk\n", "broken.pdf"),
        (b"\xd0\xcf\x11\xe0junkjunkjunk", "legacy.doc"),
    ],
)
def test_error_payload_never_leaks_server_paths(payload, file_name):
    result = parse_pdf_bytes(payload, box_id=BOX, file_name=file_name)
    blob = repr(result.error.to_dict()) + repr(result.to_payload())

    for needle in (str(ROOT), "\\Users\\", "C:/", "C:\\", ".venv"):
        assert needle not in blob

def test_unreadable_file_reports_retryable_read_error(tmp_path, monkeypatch):
    from pathlib import Path as RealPath

    from labbox.parsing import INPUT_READ_FAILED, parse_pdf_file

    def explode(self, *args, **kwargs):
        raise OSError("device gone")

    monkeypatch.setattr(RealPath, "read_bytes", explode)
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.7" + bytes([10]))

    result = parse_pdf_file(pdf, box_id=BOX)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == INPUT_READ_FAILED
    assert result.error.retryable is True
    assert result.error.details == {"file_name": "paper.pdf", "reason": "OSError"}
