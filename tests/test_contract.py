"""Contract conformance: field names, status enum, null/[] rules, error shape."""

from __future__ import annotations

import json
import re
from pathlib import Path

from labbox.parsing import (
    SCHEMA_VERSION,
    EvidenceSpan,
    Paper,
    ProcessingStatus,
    async_response,
    parse_pdf_bytes,
    parse_pasted_text,
)

BOX = "box-33333333-3333-3333-3333-333333333333"
CONTRACT_DOC = Path(__file__).resolve().parents[1] / "docs" / "数据结构与接口字段约定.md"

# docs/数据结构与接口字段约定.md sections 4 and 5.
PAPER_FIELDS = [
    "id",
    "schema_version",
    "box_id",
    "title",
    "authors",
    "year",
    "abstract",
    "keywords",
    "language",
    "source_type",
    "source_url",
    "doi",
    "metadata_review",
    "metadata_evidence_ids",
    "file_name",
    "file_size_bytes",
    "file_ref",
    "processing_status",
    "warnings",
    "created_at",
    "updated_at",
]
SPAN_FIELDS = [
    "id",
    "schema_version",
    "box_id",
    "paper_id",
    "section",
    "page_start",
    "page_end",
    "paragraph_index",
    "text",
    "translated_text",
    "translated_language",
    "translation_status",
    "language",
    "created_at",
]


def test_paper_and_span_dicts_match_the_contract_field_lists():
    result = parse_pasted_text(
        "Batch tests reached 46.2 mg/g within 120 min at pH 3 for the biochar samples.\n\n"
        "The pseudo-second-order model described the kinetic data with R2 above 0.999.\n",
        box_id=BOX,
    )

    assert list(result.paper.to_dict().keys()) == PAPER_FIELDS
    assert list(result.spans[0].to_dict().keys()) == SPAN_FIELDS
    assert all(span.schema_version == SCHEMA_VERSION for span in result.spans)


def test_missing_scalars_are_null_and_lists_are_empty(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")
    payload = json.loads(json.dumps(result.to_payload()))
    paper = payload["paper"]

    # Not extracted in task 3.2 -> null / [], never a placeholder string.
    assert paper["authors"] == []
    assert paper["year"] is None
    assert paper["source_url"] is None
    assert paper["keywords"] == []
    assert paper["metadata_review"] == {}
    assert paper["metadata_evidence_ids"] == {}
    assert payload["spans"][0]["translated_text"] is None
    assert paper["created_at"].endswith("Z") and "T" in paper["created_at"]


def test_status_values_are_the_agreed_enum():
    assert [status.value for status in ProcessingStatus] == [
        "queued",
        "processing",
        "completed",
        "partial",
        "failed",
    ]


def test_async_response_shape_for_success_and_failure(synthetic_paper_pdf, scanned_pdf):
    ok = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")
    response = async_response(ok, request_id="req-1")

    assert set(response) == {"request_id", "processing_status", "data", "warnings", "error"}
    assert response["request_id"] == "req-1"
    assert response["processing_status"] == "completed"
    assert response["error"] is None
    assert response["data"]["paper"]["id"] == ok.paper.id

    bad = parse_pdf_bytes(scanned_pdf, box_id=BOX, file_name="scan.pdf")
    failed = async_response(bad)

    assert failed["processing_status"] == "failed"
    assert failed["data"] is None, "a failure must not be wrapped as an empty success"
    assert failed["warnings"] == []
    assert set(failed["error"]) == {"code", "message", "details", "retryable"}


def test_partial_result_lists_warnings_on_the_paper_object(tmp_path):
    import make_samples  # noqa: F401  (fixture conftest already adds tools/ to sys.path)

    payload = make_samples.build_pdf(
        [[("Only body text here with no abstract heading at all and enough length.", 10.0, False)]]
    )
    result = parse_pdf_bytes(payload, box_id=BOX, file_name="bare.pdf")

    assert result.status is ProcessingStatus.PARTIAL
    assert result.paper.warnings == result.warnings
    assert result.paper.processing_status == "partial"
    assert len(result.warnings) == 2


def test_evidence_span_objects_are_dataclass_instances(synthetic_paper_pdf):
    result = parse_pdf_bytes(synthetic_paper_pdf, box_id=BOX, file_name="paper.pdf")

    assert isinstance(result.paper, Paper)
    assert all(isinstance(span, EvidenceSpan) for span in result.spans)


def _doc_table_fields(heading: str) -> list[str]:
    """Field names listed in a contract section's first table, in document order."""

    text = CONTRACT_DOC.read_text(encoding="utf-8")
    start = text.index(heading) + len(heading)
    rest = text[start:]
    stop = re.search(r"^#{2,3} ", rest, re.MULTILINE)
    section = rest[: stop.start() if stop else len(rest)]
    return [match.group(1) for match in re.finditer(r"^\| `(\w+)` \|", section, re.MULTILINE)]


def test_the_contract_doc_lists_the_same_fields_as_the_objects():
    assert _doc_table_fields("## 4. 论文") == PAPER_FIELDS
    assert _doc_table_fields("## 5. 证据片段") == SPAN_FIELDS
