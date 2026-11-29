"""Processing states and error reporting for extraction (task 3.6).

`completed` must mean "every non-empty field is grounded", `partial` must explain
itself through warnings, and `failed` must be an explicit failure with a stable
code — never a zero-record success.
"""

from __future__ import annotations

from pathlib import Path

from labbox.boxscope.errors import BOX_CONTEXT_REQUIRED, CROSS_BOX_REFERENCE
from labbox.extraction import (
    INPUT_UNREADABLE,
    NO_EXPERIMENT_INFO,
    audit_provenance,
    extract_experiments,
    extract_from_store,
    status_is_consistent,
)
from labbox.parsing import parse_pasted_text
from labbox.parsing.models import async_response
from labbox.parsing.store import PaperStore

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ZH = ROOT / "samples" / "synthetic_experiment_zh.txt"
SAMPLE_PDF = ROOT / "samples" / "synthetic_experiment_paper.pdf"

BOX = "box-88888888-8888-8888-8888-888888888888"
OTHER_BOX = "box-99999999-9999-9999-9999-999999999999"

INTRO_ONLY = (
    "Dyes discharged from textile effluents remain a persistent water quality problem. "
    "Low-cost sorbents have been discussed widely in the literature, but this paragraph "
    "reports no experiment of its own."
)


def _parse_zh():
    return parse_pasted_text(SAMPLE_ZH.read_text(encoding="utf-8"), box_id=BOX)


def _parse_pdf():
    from labbox.parsing import parse_pdf_file

    return parse_pdf_file(SAMPLE_PDF, box_id=BOX)


def test_completed_means_every_field_is_grounded_and_nothing_is_pending():
    parsed = _parse_zh()
    result = extract_experiments(parsed.paper, parsed.spans, box_id=BOX)

    assert result.status.value == "completed"
    assert result.warnings == []
    assert audit_provenance(result.records, parsed.spans) == []
    assert status_is_consistent(result.status.value, result.warnings, result.records)
    for record in result.records:
        assert record.review_status == "pending"
        assert all(entry.review_status == "pending" for entry in record.entries())


def test_partial_lists_warnings_that_name_the_record_and_field():
    parsed = _parse_pdf()
    result = extract_experiments(parsed.paper, parsed.spans, box_id=BOX)

    assert result.status.value == "partial"
    assert result.warnings
    assert status_is_consistent(result.status.value, result.warnings, result.records)
    joined = "\n".join(result.warnings)
    assert "5 to 100 mg/L" in joined or "about 12.5 mg/g" in joined
    assert "needs_review" in joined
    assert all(isinstance(warning, str) and warning.strip() for warning in result.warnings)


def test_no_experiment_information_is_a_failure_not_an_empty_success():
    parsed = parse_pasted_text(INTRO_ONLY, box_id=BOX)
    result = extract_experiments(parsed.paper, parsed.spans, box_id=BOX)

    assert result.status.value == "failed"
    assert result.records == []
    assert result.error.code == NO_EXPERIMENT_INFO
    assert result.error.retryable is False
    assert "未找到" in result.error.message
    assert "C:" not in result.error.message and "/" not in result.error.message

    response = async_response(result)
    assert response["processing_status"] == "failed"
    assert response["data"] is None
    assert response["error"]["code"] == NO_EXPERIMENT_INFO


def test_paper_without_evidence_spans_is_unreadable_input():
    parsed = parse_pasted_text(INTRO_ONLY, box_id=BOX)
    result = extract_experiments(parsed.paper, [], box_id=BOX)

    assert result.status.value == "failed"
    assert result.error.code == INPUT_UNREADABLE
    assert result.error.retryable is True
    assert result.records == []


def test_unknown_paper_in_a_box_fails_without_leaking_details():
    store = PaperStore()
    store.add(_parse_zh())
    result = extract_from_store(store, box_id=BOX, paper_id="missing-paper")

    assert result.status.value == "failed"
    assert result.error.code == CROSS_BOX_REFERENCE
    assert result.records == []
    # The message never echoes ids; details may reiterate what the caller sent.
    assert "missing-paper" not in result.error.message
    assert result.error.details == {"paper_id": "missing-paper"}


def test_a_paper_of_another_box_is_not_extracted():
    parsed = _parse_zh()
    result = extract_experiments(parsed.paper, parsed.spans, box_id=OTHER_BOX)

    assert result.status.value == "failed"
    assert result.error.code == CROSS_BOX_REFERENCE
    assert result.records == []
    assert result.error.details == {"paper_id": parsed.paper.id}


def test_fragments_from_another_paper_or_box_are_ignored():
    parsed = _parse_zh()
    other = _parse_pdf()  # different paper, different span ids

    result = extract_experiments(parsed.paper, list(other.spans), box_id=BOX)

    assert result.status.value == "failed"
    assert result.error.code == INPUT_UNREADABLE


def test_missing_box_scope_is_a_failed_response_not_an_exception():
    parsed = _parse_zh()

    result = extract_experiments(parsed.paper, parsed.spans, box_id="")

    assert result.status.value == "failed"
    assert result.error.code == BOX_CONTEXT_REQUIRED
    assert result.error.retryable is False
    assert parsed.paper.id not in result.error.message


def test_store_round_trip_extracts_the_same_records():
    parsed = _parse_zh()
    store = PaperStore()
    store.add(parsed)
    reloaded = PaperStore.load(store.export())

    direct = extract_experiments(parsed.paper, parsed.spans, box_id=BOX)
    restored = extract_from_store(reloaded, box_id=BOX, paper_id=parsed.paper.id)

    def projection(result):
        return [
            (
                record.name,
                record.research_object,
                [
                    (entry.name, entry.raw_value, entry.normalized_value, entry.review_status)
                    for entry in record.entries()
                ],
                record.limitations,
            )
            for record in result.records
        ]

    assert restored.status is direct.status
    assert restored.warnings == direct.warnings
    assert projection(restored) == projection(direct)
