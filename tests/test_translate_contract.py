"""Contract shape tests for the translation objects.

The field lists here are the promise made to member A in
`docs/数据结构与接口字段约定.md` section 5.1, and the last tests check that the
document really still says what the code emits. Field order matters: the index
JSON is read by people as well as by code.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from labbox.parsing import parse_pasted_text
from labbox.parsing.models import ErrorInfo, ProcessingStatus, async_response
from labbox.translation import models as translation_models
from labbox.translation import errors as error_codes
from labbox.translation.errors import TranslationError
from labbox.translation.models import (
    TranslationSegment,
    TranslationTask,
    task_from_dict,
    translation_response,
)

DOC_PATH = Path(__file__).resolve().parents[1] / "docs" / "数据结构与接口字段约定.md"

BOX = "box-cccccccc-0000-0000-0000-000000000003"
PAPER = "paper-0001"

TASK_FIELDS = [
    "id",
    "schema_version",
    "box_id",
    "paper_id",
    "target_language",
    "source_language",
    "processing_status",
    "client_kind",
    "progress",
    "segments",
    "warnings",
    "error",
    "retryable",
    "created_at",
    "updated_at",
    "completed_at",
]
SEGMENT_FIELDS = [
    "evidence_id",
    "paragraph_index",
    "source_language",
    "target_language",
    "translated_text",
    "processing_status",
    "unit_count",
    "from_existing",
    "error",
]
PROGRESS_FIELDS = ["requested", "completed", "failed", "pending", "skipped_existing"]
ENVELOPE_FIELDS = ["request_id", "processing_status", "data", "warnings", "error"]
ERROR_FIELDS = ["code", "message", "details", "retryable"]


def sample_task(*, status: str = ProcessingStatus.PARTIAL.value) -> TranslationTask:
    return TranslationTask(
        box_id=BOX,
        paper_id=PAPER,
        target_language="zh",
        source_language="en",
        processing_status=status,
        client_kind="dev_placeholder",
        segments=[
            TranslationSegment(
                evidence_id="span-1",
                paragraph_index=0,
                target_language="zh",
                translated_text="生物炭在 500 摄氏度下热解 2 小时制得。",
                processing_status=ProcessingStatus.COMPLETED.value,
                source_language="en",
            ),
            TranslationSegment(
                evidence_id="span-2",
                paragraph_index=1,
                target_language="zh",
                processing_status=ProcessingStatus.FAILED.value,
                source_language="en",
                unit_count=2,
                error=TranslationError(error_codes.EMPTY_RESULT).error_info,
            ),
        ],
    )


def test_task_dict_uses_the_documented_field_list_in_order():
    assert list(sample_task().to_dict().keys()) == TASK_FIELDS


def test_segment_dict_uses_the_documented_field_list_in_order():
    assert list(sample_task().segments[0].to_dict().keys()) == SEGMENT_FIELDS


def test_progress_always_reports_the_five_documented_counters():
    task = TranslationTask(box_id=BOX, paper_id=PAPER, target_language="zh")

    assert list(task.progress.keys()) == PROGRESS_FIELDS
    assert task.progress == dict.fromkeys(PROGRESS_FIELDS, 0)

    task.segments = sample_task().segments
    assert task.progress == {
        "requested": 2,
        "completed": 1,
        "failed": 1,
        "pending": 0,
        "skipped_existing": 0,
    }


def test_a_fresh_task_uses_null_and_empty_list_conventions():
    task = TranslationTask(box_id=BOX, paper_id=PAPER, target_language="")

    payload = task.to_dict()
    assert payload["segments"] == []
    assert payload["warnings"] == []
    assert payload["error"] is None
    assert payload["completed_at"] is None
    assert payload["schema_version"] == translation_models.SCHEMA_VERSION
    assert payload["processing_status"] == ProcessingStatus.QUEUED.value
    assert task.retryable is False


def test_error_objects_keep_the_contract_keys():
    error = sample_task().segments[1].error

    assert list(error.to_dict().keys()) == ERROR_FIELDS
    assert error.code == error_codes.EMPTY_RESULT
    assert error.retryable is True
    assert re.search(r"[一-鿿]", error.message), "user-facing messages stay Chinese"


def test_every_payload_is_json_serialisable():
    task = sample_task()

    restored = json.loads(json.dumps(task.to_dict(), ensure_ascii=False))

    assert restored["segments"][1]["error"]["code"] == error_codes.EMPTY_RESULT
    assert isinstance(restored["progress"]["completed"], int)


def test_the_translation_envelope_matches_the_shared_async_response_shape():
    task = sample_task()
    envelope = translation_response(task, request_id="req-1")

    assert list(envelope.keys()) == ENVELOPE_FIELDS
    assert envelope["request_id"] == "req-1"
    assert envelope["processing_status"] == ProcessingStatus.PARTIAL.value

    parsed = parse_pasted_text(
        "Biochar was pyrolysed at 500 degrees Celsius for 2 h under nitrogen flow.\n\n"
        "The adsorption capacity reached 46.2 mg/g at pH 3 within 120 min under 100 rpm.\n",
        box_id=BOX,
    )
    assert set(envelope) == set(async_response(parsed)), "one envelope, not one per task"


def test_a_refused_request_returns_null_data_and_an_error():
    task = sample_task(status=ProcessingStatus.FAILED.value)
    task.segments = []
    task.error = TranslationError(error_codes.TARGET_LANGUAGE_REQUIRED).error_info

    envelope = translation_response(task)

    assert envelope["data"] is None
    assert envelope["error"]["code"] == error_codes.TARGET_LANGUAGE_REQUIRED
    assert envelope["error"]["retryable"] is False
    assert isinstance(envelope["request_id"], str) and envelope["request_id"]


def test_a_failed_run_still_hands_back_the_segments_to_retry():
    task = sample_task(status=ProcessingStatus.FAILED.value)
    task.error = TranslationError(error_codes.NO_USABLE_OUTPUT).error_info

    data = translation_response(task)["data"]

    assert data == {"translation_task": task.to_dict()}
    assert [segment["processing_status"] for segment in data["translation_task"]["segments"]] == [
        "completed",
        "failed",
    ]


def test_a_saved_task_can_be_reloaded_without_losing_the_contract_fields():
    task = sample_task()
    task.warnings = ["1 个片段翻译失败，可重试。"]

    restored = task_from_dict(json.loads(json.dumps(task.to_dict(), ensure_ascii=False)))

    assert restored.to_dict() == task.to_dict()
    assert isinstance(restored.segments[1].error, ErrorInfo)
    assert restored.segment("span-2").error.code == error_codes.EMPTY_RESULT
    assert restored.retryable is True


def test_restoring_a_truncated_error_record_still_produces_a_safe_error():
    raw = sample_task().to_dict()
    raw["segments"][1]["error"] = {"message": "模型返回了内部地址"}

    restored = task_from_dict(raw)

    error = restored.segments[1].error
    assert error.code == error_codes.CLIENT_UNAVAILABLE
    assert "内部地址" not in error.message


def test_documented_error_codes_are_exactly_the_codes_the_code_emits():
    documented = set(re.findall(r"`(TRANSLATE_[A-Z_]+)`", DOC_PATH.read_text(encoding="utf-8")))
    emitted = {
        value
        for value in vars(error_codes).values()
        if isinstance(value, str) and value.startswith("TRANSLATE_")
    }

    assert emitted <= documented, f"undocumented codes: {sorted(emitted - documented)}"
    assert len(emitted) == len({code for code in emitted})


def test_documented_field_names_match_the_serialised_objects():
    doc = DOC_PATH.read_text(encoding="utf-8")

    for field in [*TASK_FIELDS, *SEGMENT_FIELDS, *PROGRESS_FIELDS]:
        assert f"`{field}`" in doc, f"{field} is emitted but not documented"
    for span_field in ("translated_text", "translated_language", "translation_status"):
        assert f"`{span_field}`" in doc


def test_the_translation_section_documents_the_isolation_and_no_guess_rules():
    doc = DOC_PATH.read_text(encoding="utf-8")
    section = doc[doc.index("### 5.1 翻译任务") : doc.index("## 6. ")]

    for phrase in ("不猜测", "不覆盖", "只提交未完成的片段", "不算成功译文", "dev_placeholder"):
        assert phrase in section, f"{phrase} is a rule member A must be able to read"
